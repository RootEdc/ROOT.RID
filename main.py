#!/usr/bin/env python3
"""ROOT.RID 1.0 — root.edc. Passive research and offline laboratory."""
import argparse
import asyncio
import json
import logging
from logging.handlers import RotatingFileHandler
import signal
import sys
from pathlib import Path
from core.config import ROOT, state_dir, load, save
from core.events import Reception
from core.tracker import Tracker
from database.store import Store, export
from decoder.astm import decode
from hardware.diagnostics import diagnose
from simulator.engine import Engine, DEFAULT, load as load_scenario, save as save_scenario
from security_lab.analysis import inspect, fuzz, benchmark, cpbs_session_test, cpbs_heartbeat_inspect, telemetry_anomalies, validate_serial
from pcap.tools import Writer, events as pcap_events, capture

VERSION = '1.0.2'

def open_store():
    store = Store(state_dir() / 'root-rid.db')
    seed = ROOT / 'data/identification.json'
    if store.stats()['rules'] == 0 and seed.exists():
        rules=json.loads(seed.read_text())
        oui=ROOT / 'data/oui.json'
        if oui.exists():rules.extend(json.loads(oui.read_text()))
        store.import_rules(rules)
    elif (ROOT / 'data/oui.json').exists() and not store.conn.execute("SELECT 1 FROM rules WHERE kind='oui' AND source LIKE 'IEEE Registration Authority%' LIMIT 1").fetchone():
        store.import_rules(json.loads((ROOT / 'data/oui.json').read_text()))
    return store

def output(value, path=None):
    data = json.dumps(value, indent=2)
    if path:
        Path(path).write_text(data + '\n')
    else:
        print(data)

async def scan(store, cfg, args):
    from scanner.combined import Scanner
    tracker = Tracker(store, cfg)
    scanner = Scanner(tracker, cfg)
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, scanner.stop.set)
    await scanner.start()
    try:
        try:
            await asyncio.wait_for(scanner.stop.wait(), args.seconds)
        except asyncio.TimeoutError:
            pass
    finally:
        await scanner.close()
    return {'status': scanner.status, 'statistics': dict(tracker.stats), 'active_tracks': list(tracker.tracks.values())}

def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--version', action='version', version=VERSION)
    sub = p.add_subparsers(dest='command')
    sub.add_parser('tui')
    diag = sub.add_parser('diagnose'); diag.add_argument('--output')
    dec = sub.add_parser('decode'); dec.add_argument('hex')
    s = sub.add_parser('scan'); s.add_argument('--wifi'); s.add_argument('--ble'); s.add_argument('--no-ble', action='store_true'); s.add_argument('--seconds', type=float, default=30); s.add_argument('--output')
    sim = sub.add_parser('simulate'); sim.add_argument('--scenario'); sim.add_argument('--output', required=True); sim.add_argument('--format', choices=['pcap','jsonl'], default='pcap')
    ex = sub.add_parser('scenario'); ex.add_argument('--output', required=True)
    lab = sub.add_parser('lab'); lab.add_argument('action', choices=['fuzz','benchmark','protocol','cpbs','cpbs-heartbeat','identity','anomalies','collisions']); lab.add_argument('--iterations', type=int, default=10000); lab.add_argument('--hex'); lab.add_argument('--serial'); lab.add_argument('--input'); lab.add_argument('--output')
    pc = sub.add_parser('pcap'); pc.add_argument('action', choices=['replay','export','filter','stats','capture']); pc.add_argument('--input'); pc.add_argument('--output'); pc.add_argument('--format', choices=['json','csv'], default='json'); pc.add_argument('--wifi'); pc.add_argument('--seconds', type=float, default=30)
    db = sub.add_parser('database'); db.add_argument('action', choices=['lookup','import-faa','import-json','backup','stats','update']); db.add_argument('value', nargs='?', default=''); db.add_argument('--mac', default='')
    hist = sub.add_parser('history'); hist.add_argument('action', choices=['list','export','stats','sessions','prune','delete']); hist.add_argument('--manufacturer'); hist.add_argument('--model'); hist.add_argument('--transport'); hist.add_argument('--session', type=int); hist.add_argument('--output'); hist.add_argument('--format', choices=['json','csv'], default='json'); hist.add_argument('--confirm-delete', action='store_true')
    settings = sub.add_parser('settings'); settings.add_argument('action', choices=['show','set','reset']); settings.add_argument('key', nargs='?'); settings.add_argument('value', nargs='?')
    return p

def required(value, name):
    if not value:
        raise ValueError(name + ' is required')
    return value

def replay(store, cfg, path, mode='pcap-replay'):
    tracker, counters = Tracker(store, cfg, mode), {}
    try:
        # Offline order uses a logical monotonic timeline; old wall times cannot expire live records.
        first = None
        for i, event in enumerate(pcap_events(path, counters)):
            first = event.timestamp if first is None else first
            tracker.accept(event, now=max(0, event.timestamp - first))
        return {'capture': counters, 'statistics': dict(tracker.stats), 'collisions': tracker.collisions()}
    finally:
        tracker.close()

def dispatch(args, store, cfg):
    cmd = args.command
    if cmd == 'diagnose':
        return output(diagnose(), args.output)
    if cmd == 'decode':
        return output(decode(bytes.fromhex(args.hex)))
    if cmd == 'scenario':
        save_scenario(DEFAULT, args.output)
        return output({'saved': args.output})
    if cmd == 'simulate':
        engine = Engine(load_scenario(args.scenario) if args.scenario else None)
        count = 0
        if args.format == 'pcap':
            with Writer(args.output) as writer:
                for event in engine.events():
                    writer.event(event); count += 1
        else:
            with open(args.output, 'w') as f:
                for event in engine.events():
                    f.write(json.dumps(event.as_dict()) + '\n'); count += 1
        return output({'synthetic': True, 'radio_transmission': False, 'events': count, 'output': args.output})
    if cmd == 'scan':
        if not 0 < args.seconds <= 86400:
            raise ValueError('Scan duration must be 0..86400 seconds')
        if args.wifi:
            cfg['wifi_interface'] = args.wifi
        if args.ble:
            cfg['ble_adapter'] = args.ble
        if args.no_ble:
            cfg['ble_adapter'] = None
        return output(asyncio.run(scan(store, cfg, args)), args.output)
    if cmd == 'lab':
        if args.action == 'fuzz': result = fuzz(args.iterations)
        elif args.action == 'benchmark': result = benchmark(args.iterations)
        elif args.action == 'protocol': result = inspect(bytes.fromhex(required(args.hex, '--hex')))
        elif args.action == 'cpbs': result = cpbs_session_test()
        elif args.action == 'cpbs-heartbeat': result = cpbs_heartbeat_inspect(bytes.fromhex(required(args.hex, '--hex')))
        elif args.action == 'identity': result = validate_serial(required(args.serial, '--serial'))
        elif args.action == 'collisions': result = replay(store, cfg, required(args.input, '--input'), 'collision-lab')
        else: result = telemetry_anomalies(pcap_events(required(args.input, '--input')))
        return output(result, args.output)
    if cmd == 'database':
        if args.action == 'update':
            from database.update import update_faa
            result = update_faa(store)
        elif args.action == 'lookup': result = store.lookup(args.value, args.mac)
        elif args.action == 'stats': result = store.stats()
        elif args.action == 'backup': result = {'backup': str(store.backup())}
        elif args.action == 'import-faa': result = store.import_faa(required(args.value, 'database path'))
        else: result = store.import_rules(json.loads(Path(required(args.value, 'JSON path')).read_text()))
        return output(result)
    if cmd == 'history':
        filters = dict(manufacturer=args.manufacturer, model=args.model, transport=args.transport, session=args.session)
        if args.action == 'list': return output(list(store.events(**filters)))
        if args.action == 'export':
            export(store.events(**filters), required(args.output, '--output'), args.format)
            return output({'output': args.output})
        if args.action == 'stats':
            return output([dict(r) for r in store.conn.execute('SELECT session,transport,count(*) AS messages,min(time) AS first_seen,max(time) AS last_seen FROM events GROUP BY session,transport')])
        if args.action == 'sessions': return output([dict(r) for r in store.conn.execute('SELECT * FROM sessions ORDER BY id DESC')])
        if args.action == 'prune': return output({'deleted': store.prune(cfg['retention_days'])})
        if not args.confirm_delete: raise ValueError('Deleting history requires --confirm-delete')
        store.delete_history(); return output({'history_deleted': True})
    if cmd == 'settings':
        if args.action == 'reset':
            from core.config import DEFAULTS
            save(DEFAULTS); return output(DEFAULTS)
        if args.action == 'set':
            required(args.key, 'key'); required(args.value, 'value')
            if args.key not in cfg: raise ValueError('Unknown setting')
            value = json.loads(args.value)
            original = cfg[args.key]
            cfg[args.key] = value
            # Reuse the canonical validation before persisting.
            from core.config import validate
            validate(cfg)
            save(cfg)
        return output(cfg)
    if cmd == 'pcap':
        if args.action == 'capture':
            if not 0 < args.seconds <= 86400: raise ValueError('Capture duration must be 0..86400 seconds')
            return output({'captured': asyncio.run(capture(required(args.wifi, '--wifi'), required(args.output, '--output'), args.seconds))})
        path = required(args.input, '--input')
        if args.action == 'replay': return output(replay(store, cfg, path))
        counters = {}
        if args.action == 'filter':
            from pcap.tools import read_packets, LAB_MAGIC, hci_events
            from scanner.wifi import parse_frame
            from decoder.astm import DecodeError
            kept = 0
            # Preserve raw input link types by requiring a single linktype for classic PCAP.
            with Writer(required(args.output, '--output')) as writer:
                for event in pcap_events(path, counters):
                    try: decode(event.payload)
                    except DecodeError: continue
                    writer.event(event); kept += 1
            return output({'kept': kept, 'capture': counters, 'format': 'ROOT.RID normalized PCAP, provenance retained'})
        def rows():
            for event in pcap_events(path, counters):
                try:
                    for msg in decode(event.payload):
                        yield {**event.as_dict(), 'message': json.dumps(msg)}
                except ValueError:
                    counters['decode_errors'] = counters.get('decode_errors', 0) + 1
        if args.action == 'export':
            export(rows(), required(args.output, '--output'), args.format)
            return output(counters)
        from collections import Counter
        counts = Counter()
        for row in rows(): counts[row['transport']] += 1
        return output({'capture': counters, 'messages_by_transport': dict(counts)})
    from ui.tui import run
    return run(store, cfg)

def main(argv=None):
    args = parser().parse_args(argv)
    cfg = load()
    logging.basicConfig(handlers=[RotatingFileHandler(state_dir() / 'root-rid.log',maxBytes=262144,backupCount=2)],level=getattr(logging,cfg['log_level'],logging.WARNING))
    store = open_store()
    try:
        store.prune(cfg['retention_days'])
        dispatch(args, store, cfg)
        return 0
    except (ValueError, OSError, RuntimeError, ImportError) as exc:
        logging.getLogger('root-rid').error('%s: %s',type(exc).__name__,exc)
        print('ROOT.RID: ' + str(exc), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    finally:
        store.close()

if __name__ == '__main__':
    sys.exit(main())
