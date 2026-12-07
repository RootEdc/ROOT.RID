from collections import Counter, OrderedDict
import hashlib
import time
from decoder.astm import decode, DecodeError

class Tracker:
    def __init__(self, store, config, mode='live'):
        self.store, self.config = store, config
        self.session = store.session(mode)
        self.tracks = OrderedDict()
        self.seen = OrderedDict()
        self.stats = Counter()
        self.started = time.monotonic()
        self.closed = False

    def accept(self, event, now=None):
        now = time.monotonic() if now is None else now
        self.expire(now)
        self.stats['received'] += 1
        source = ('synthetic' if event.synthetic else 'observed', event.transport, event.source)
        key = (*source, hashlib.blake2s(event.payload, digest_size=12).digest())
        duplicate = key in self.seen and now - self.seen[key] < self.config['dedup_seconds']
        self.seen[key] = now
        self.seen.move_to_end(key)
        while len(self.seen) > self.config['max_tracks'] * 12:
            self.seen.popitem(last=False)
        try:
            messages = decode(event.payload)
        except DecodeError:
            self.stats['malformed'] += 1
            return []
        if source not in self.tracks:
            if len(self.tracks) >= self.config['max_tracks']:
                self.tracks.popitem(last=False)
                self.stats['evicted'] += 1
            self.tracks[source] = {'source': event.source, 'transport': event.transport, 'synthetic': event.synthetic,
                                   'first_seen': event.timestamp, 'claims': {}, 'identifiers': [], 'matches': []}
        track = self.tracks[source]
        track.update(last_seen=event.timestamp, seen_monotonic=now, rssi=event.rssi, channel=event.channel)
        self.tracks.move_to_end(source)
        if duplicate:
            self.stats['duplicates'] += 1
            return []
        for msg in messages:
            self.stats['decoded'] += 1
            self.stats[msg['type']] += 1
            if msg.get('identifier'):
                identity = (msg['id_type'], msg['identifier'])
                if identity not in track['identifiers']:
                    track['identifiers'].append(identity)
                    track['identifiers'] = track['identifiers'][-8:]
                track.update(identifier=msg['identifier'], id_type=msg['id_type_name'])
                # Serial rules apply only to serial IDs, never a CAA or session identifier.
                track['matches'] = self.store.lookup(msg['identifier'] if msg['id_type'] == 1 else '', event.source)
            track['claims'][msg['type']] = msg
            saved = dict(msg)
            saved['identifier'] = track.get('identifier', '')
            self.store.event(self.session, event, saved, track['matches'])
        return messages

    def expire(self, now=None):
        now = time.monotonic() if now is None else now
        for k in list(self.tracks):
            if now - self.tracks[k]['seen_monotonic'] > self.config['inactive_seconds']:
                del self.tracks[k]
                self.stats['expired'] += 1
        while self.seen and now - next(iter(self.seen.values())) > self.config['dedup_seconds']:
            self.seen.popitem(last=False)

    def collisions(self):
        by_id = {}
        for track in self.tracks.values():
            for kind, identifier in track['identifiers']:
                by_id.setdefault((kind, identifier), []).append(track['source'])
        return [{'id_type': k[0], 'identifier': k[1], 'sources': sorted(set(v)), 'status': 'candidate: multiple radios can belong to one aircraft'}
                for k, v in by_id.items() if len(set(v)) > 1]

    def close(self):
        if not self.closed:
            self.store.end_session(self.session)
            self.closed = True
