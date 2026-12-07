"""Indexed identification rules and a bounded, session-aware history."""
import csv
from contextlib import closing
import json
import re
import sqlite3
import time
from pathlib import Path

SCHEMA = '''
CREATE TABLE IF NOT EXISTS rules (
 id INTEGER PRIMARY KEY, kind TEXT NOT NULL, value TEXT NOT NULL,
 end_value TEXT NOT NULL DEFAULT '', manufacturer TEXT NOT NULL, model TEXT NOT NULL DEFAULT '',
 source TEXT NOT NULL, confidence TEXT NOT NULL, updated TEXT NOT NULL DEFAULT '',
 UNIQUE(kind,value,end_value,manufacturer,model,source));
CREATE INDEX IF NOT EXISTS rules_lookup ON rules(kind,value);
CREATE TABLE IF NOT EXISTS sessions (id INTEGER PRIMARY KEY, started REAL, ended REAL, mode TEXT);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, session INTEGER REFERENCES sessions(id),
 time REAL, source TEXT, transport TEXT, identifier TEXT, manufacturer TEXT, model TEXT, data TEXT);
CREATE INDEX IF NOT EXISTS events_time ON events(time);
CREATE INDEX IF NOT EXISTS events_session ON events(session,time);
CREATE INDEX IF NOT EXISTS events_filter ON events(manufacturer,model,transport);
'''

class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute('PRAGMA journal_mode=WAL')
        self.conn.execute('PRAGMA foreign_keys=ON')
        self.conn.executescript(SCHEMA)
        self.pending = 0

    def close(self):
        self.conn.commit()
        self.conn.close()

    def flush(self):
        self.conn.commit()
        self.pending = 0

    def backup(self):
        self.flush()
        target = self.path.with_name(self.path.name + '.backup-' + str(time.time_ns()))
        with closing(sqlite3.connect(str(target))) as dst:
            self.conn.backup(dst)
        return target

    def import_rules(self, rows, replace_source=None):
        # Validate before touching current rules. A failed import keeps the old database.
        values = []
        for r in rows:
            kind = r['kind']
            value = str(r['value']).upper()
            end = str(r.get('end_value', '')).upper()
            if kind not in ('exact', 'prefix', 'range', 'oui') or not value or len(value) > 80:
                raise ValueError('Invalid identification rule')
            if kind == 'range' and (len(value) != len(end) or value > end):
                raise ValueError('Incompatible range')
            if kind == 'oui' and not re.fullmatch('[0-9A-F]{6}', value):
                raise ValueError('OUI must contain six hex digits')
            values.append((kind, value, end, r['manufacturer'], r.get('model', ''), r['source'], r.get('confidence', 'medium'), r.get('updated', '')))
        if not values:
            raise ValueError('No valid rules to import')
        backup = self.backup()
        with self.conn:
            if replace_source:
                self.conn.execute('DELETE FROM rules WHERE source=?', (replace_source,))
            before = self.conn.total_changes
            self.conn.executemany('INSERT OR IGNORE INTO rules(kind,value,end_value,manufacturer,model,source,confidence,updated) VALUES(?,?,?,?,?,?,?,?)', values)
        return {'imported': self.conn.total_changes-before, 'records_received': len(values), 'backup': str(backup)}

    def import_faa(self, path):
        source = 'jlrjr/faa-rid-lookup (FAA public declarations)'
        rows = []
        uri = Path(path).resolve().as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True)) as db:
            db.row_factory = sqlite3.Row
            for table, kind in [('exact_serials', 'exact'), ('serial_ranges', 'range')]:
                for r in db.execute('SELECT * FROM ' + table + " WHERE deleted=0 AND status='accepted' AND description LIKE '%RID%'"):
                    start = r['serial_number'] if kind == 'exact' else r['serial_start']
                    end = '' if kind == 'exact' else r['serial_end']
                    if kind == 'range' and (len(start) != len(end) or start > end):
                        continue
                    rows.append(dict(kind=kind, value=start, end_value=end, manufacturer=r['make'] or 'Unknown', model=r['model'] or '', source=source, confidence='high' if kind == 'exact' else 'medium', updated=r['faa_updated_at'] or ''))
        return self.import_rules(rows, source)

    def lookup(self, serial='', mac=''):
        serial = serial.upper().strip()
        out = []
        if serial:
            out.extend(dict(r) for r in self.conn.execute("SELECT * FROM rules WHERE kind='exact' AND value=?", (serial,)))
            # Enumerated prefixes use the index rather than a full scan.
            for i in range(len(serial), 0, -1):
                out.extend(dict(r) for r in self.conn.execute("SELECT * FROM rules WHERE kind='prefix' AND value=?", (serial[:i],)))
            if re.fullmatch('[A-Z0-9]+', serial):
                for r in self.conn.execute("SELECT * FROM rules WHERE kind='range' AND length(value)=? AND value<=? AND end_value>=?", (len(serial), serial, serial)):
                    if serial.isdigit() == r['value'].isdigit() == r['end_value'].isdigit():
                        out.append(dict(r))
        clean = re.sub('[^0-9A-F]', '', mac.upper())
        # Locally administered MAC addresses are not evidence of a vendor allocation.
        if len(clean) == 12 and not int(clean[:2], 16) & 3:
            out.extend(dict(r) for r in self.conn.execute("SELECT * FROM rules WHERE kind='oui' AND value=?", (clean[:6],)))
        for r in out:
            r['authenticity'] = 'unverified'
            if r['kind'] == 'oui':
                r['model'] = ''
                r['confidence'] = 'low'
        return out

    def session(self, mode):
        c = self.conn.execute('INSERT INTO sessions(started,mode) VALUES(?,?)', (time.time(), mode))
        self.flush()
        return c.lastrowid

    def end_session(self, session):
        self.conn.execute('UPDATE sessions SET ended=? WHERE id=?', (time.time(), session))
        self.flush()

    def event(self, session, event, msg, matches):
        model_candidates = {(r['manufacturer'], r['model']) for r in matches}
        match = matches[0] if len(model_candidates) == 1 else ({'manufacturer': 'Ambiguous', 'model': 'Multiple candidates'} if matches else {})
        self.conn.execute('INSERT INTO events(session,time,source,transport,identifier,manufacturer,model,data) VALUES(?,?,?,?,?,?,?,?)',
                          (session, event.timestamp, event.source, event.transport, msg.get('identifier', ''), match.get('manufacturer', ''), match.get('model', ''), json.dumps({'event': event.as_dict(), 'message': msg, 'matches': matches})))
        self.pending += 1
        if self.pending >= 64:
            self.flush()

    def events(self, manufacturer=None, model=None, transport=None, session=None, limit=10000):
        where, args = [], []
        identity = [(k,v) for k,v in [('manufacturer',manufacturer),('model',model)] if v is not None]
        if identity:
            direct = ' AND '.join(k+'=?' for k,v in identity)
            candidate = ' AND '.join("json_extract(candidate.value,'$."+k+"')=?" for k,v in identity)
            where.append('((' + direct + ") OR EXISTS (SELECT 1 FROM json_each(events.data,'$.matches') AS candidate WHERE " + candidate + '))')
            args.extend(v for k,v in identity)
            args.extend(v for k,v in identity)
        for k, v in [('transport', transport), ('session', session)]:
            if v is not None:
                where.append(k + '=?')
                args.append(v)
        sql = 'SELECT * FROM events' + (' WHERE ' + ' AND '.join(where) if where else '') + ' ORDER BY time DESC,id DESC LIMIT ?'
        yield from (dict(r) for r in self.conn.execute(sql, (*args, limit)))

    def prune(self, days):
        with self.conn:
            c = self.conn.execute('DELETE FROM events WHERE time<?', (time.time() - days * 86400,))
        return c.rowcount

    def delete_history(self):
        with self.conn:
            self.conn.execute('DELETE FROM events')
            self.conn.execute('DELETE FROM sessions')

    def stats(self):
        return {t: self.conn.execute('SELECT count(*) FROM ' + t).fetchone()[0] for t in ('rules', 'sessions', 'events')}

def export(rows, path, fmt='json'):
    path = Path(path)
    if fmt == 'csv':
        it = iter(rows)
        first = next(it, None)
        with path.open('w', newline='') as f:
            if first is not None:
                writer = csv.DictWriter(f, fieldnames=list(first))
                writer.writeheader()
                for row in (first,):
                    writer.writerow({k: ("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v) for k,v in row.items()})
                for row in it:
                    writer.writerow({k: ("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v) for k,v in row.items()})
    else:
        with path.open('w') as f:
            f.write('[\n')
            for i, row in enumerate(rows):
                if i:
                    f.write(',\n')
                f.write(json.dumps(row))
            f.write('\n]\n')
