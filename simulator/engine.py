"""Offline-only telemetry generator. No sockets, HCI, subprocesses or RF writers."""
import json
import math
import random
import struct
from pathlib import Path
from core.events import Reception

DEFAULT = {'name': 'Local lab', 'seed': 17, 'steps': 30, 'interval': 1.0, 'drones': [
    {'id': 'ROOTLAB000000000001', 'model': 'Synthetic quadrotor', 'mode': 'random',
     'latitude': 52.0, 'longitude': 21.0, 'height': 30.0, 'speed': 5.0, 'transports': ['wifi-beacon', 'ble-legacy']} ]}

def validate(s):
    if not isinstance(s, dict):
        raise ValueError('Scenario must be an object')
    steps, interval, drones = s.get('steps', 30), s.get('interval', 1), s.get('drones', [])
    if not isinstance(steps, int) or not 1 <= steps <= 100000 or not isinstance(interval, (int, float)) or not .01 <= interval <= 60:
        raise ValueError('Invalid scenario duration')
    if not isinstance(drones, list) or not 1 <= len(drones) <= 128:
        raise ValueError('Scenario requires 1..128 drones')
    if not isinstance(s.get('seed',17),(int,str)):
        raise ValueError('Seed must be an integer or string')
    for d in drones:
        if not isinstance(d,dict):raise ValueError('Drone must be an object')
        ident = d.get('id', '')
        if not isinstance(ident, str) or not ident.isascii() or not 1 <= len(ident) <= 20 or not ident.isalnum():
            raise ValueError('ID must contain 1..20 ASCII alphanumerics')
        if d.get('mode', 'static') not in ('static', 'random', 'waypoint', 'manual'):
            raise ValueError('Unknown flight mode')
        for k, lo, hi, default in [('latitude', -89, 89, 52), ('longitude', -179, 179, 21), ('height', -999.5, 31767.5, 30), ('speed', 0, 254.25, 5)]:
            v = d.get(k, default)
            if not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
                raise ValueError('Invalid ' + k)
        if not d.get('transports', ['wifi-beacon']) or any(t not in ('wifi-beacon', 'wifi-nan', 'ble-legacy', 'ble-extended') for t in d.get('transports', ['wifi-beacon'])):
            raise ValueError('Unknown transport')
        waypoints = d.get('waypoints', [])
        if d.get('mode') == 'waypoint' and not waypoints:
            raise ValueError('Waypoint mode requires points')
        if not isinstance(waypoints,list):raise ValueError('Waypoints must be a list')
        for point in waypoints:
            if not isinstance(point,(list,tuple)) or len(point) != 2 or not all(isinstance(v,(int,float)) for v in point) or not -89 <= point[0] <= 89 or not -179 <= point[1] <= 179:
                raise ValueError('Invalid waypoint')
    return s

def save(scenario, path):
    validate(scenario)
    Path(path).write_text(json.dumps(scenario, indent=2))

def load(path):
    return validate(json.loads(Path(path).read_text()))

def basic(identifier):
    return bytes([2, 0x12]) + identifier.encode('ascii').ljust(20, b'\0') + b'\0' * 3

def location(lat, lon, height, speed, heading, timestamp):
    if not all(math.isfinite(v) for v in (lat, lon, height, speed, heading, timestamp)):
        raise ValueError('Non-finite telemetry')
    b = bytearray(25)
    multiplier = speed > 63.75
    heading = round(heading) % 360
    b[0:5] = bytes([0x12, 0x20 | (1 if multiplier else 0) | (2 if heading >= 180 else 0), heading % 180,
                     min(254 if multiplier else 255, round((speed - 63.75) / .75 if multiplier else speed / .25)), 126])
    struct.pack_into('<iiHHH', b, 5, round(lat * 1e7), round(lon * 1e7), 0, 0, round((height + 1000) * 2))
    struct.pack_into('<H', b, 21, round(timestamp % 3600 * 10))
    return bytes(b)

def pack(messages):
    if not 1 <= len(messages) <= 9 or any(len(m) != 25 for m in messages):
        raise ValueError('Invalid pack')
    return bytes([0xf2, 25, len(messages)]) + b''.join(messages)

class Engine:
    def __init__(self, scenario=None):
        self.scenario = validate(json.loads(json.dumps(scenario or DEFAULT)))
        self.rng = random.Random(self.scenario.get('seed', 17))
        self.state = [dict(d, latitude=d.get('latitude', 52.), longitude=d.get('longitude', 21.), heading=0., waypoint=0) for d in self.scenario['drones']]
        self.tick = 0

    def manual(self, key):
        headings = {'w': 0, 'd': 90, 's': 180, 'a': 270}
        if key in headings:
            for d in self.state:
                if d.get('mode') == 'manual':
                    self._move(d, headings[key], d.get('speed', 5) * self.scenario.get('interval', 1))

    def _move(self, d, heading, distance):
        rad = math.radians(heading)
        d['latitude'] = max(-89., min(89., d['latitude'] + math.cos(rad) * distance / 111320))
        d['longitude'] = ((d['longitude'] + math.sin(rad) * distance / (111320 * math.cos(math.radians(d['latitude']))) + 180) % 360) - 180
        d['heading'] = heading % 360

    def step(self):
        interval = self.scenario.get('interval', 1.)
        for i, d in enumerate(self.state):
            mode, speed = d.get('mode', 'static'), d.get('speed', 5.)
            if mode == 'random':
                self._move(d, d['heading'] + self.rng.uniform(-30, 30), speed * interval)
            elif mode == 'waypoint':
                lat, lon = d['waypoints'][d['waypoint']]
                north = (lat - d['latitude']) * 111320
                east = (lon - d['longitude']) * 111320 * math.cos(math.radians(d['latitude']))
                dist = math.hypot(north, east)
                self._move(d, math.degrees(math.atan2(east, north)), min(dist, speed * interval))
                if dist <= speed * interval:
                    d['waypoint'] = (d['waypoint'] + 1) % len(d['waypoints'])
        events = self.preview()
        self.tick += 1
        return events

    def snapshot(self):
        """Save editable scenario state, omitting transient waypoint/heading cursors."""
        return dict(self.scenario, drones=[{k:v for k,v in d.items() if k not in ('heading','waypoint')} for d in self.state])

    def preview(self):
        """Encode current state without moving aircraft or advancing scenario time."""
        events = []
        interval = self.scenario.get('interval', 1.)
        for i, d in enumerate(self.state):
            mode, speed = d.get('mode', 'static'), d.get('speed', 5.)
            msgs = [basic(d['id']), location(d['latitude'], d['longitude'], d.get('height', 30), 0 if mode == 'static' else speed, d['heading'], self.tick * interval)]
            for transport in d.get('transports', ['wifi-beacon']):
                payloads = msgs if transport == 'ble-legacy' else [pack(msgs)]
                for payload in payloads:
                    events.append(Reception(payload, f'02:00:00:00:{i >> 8:02x}:{i & 255:02x}', transport,
                                            1700000000 + self.tick * interval, -45 - i % 30, 6 if transport.startswith('wifi') else None, True))
        return events

    def events(self):
        for _ in range(self.scenario.get('steps', 30)):
            yield from self.step()
