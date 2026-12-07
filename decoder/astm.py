"""Strict 25-byte OpenDroneID decoder. Layout reference: opendroneid-core-c.

Broadcast claims remain unverified even when syntactically valid.
Supports the common F3411 / EN 4709-002 wire layout, protocol versions 0..2.
No claim of standards certification or cryptographic identity verification.
"""
import struct

TYPES = {0: 'Basic ID', 1: 'Location', 2: 'Authentication', 3: 'Self ID', 4: 'System', 5: 'Operator ID'}
ID_TYPES = {0: 'None', 1: 'Serial number', 2: 'CAA registration', 3: 'UTM UUID', 4: 'Session ID'}

class DecodeError(ValueError):
    pass

def text(b):
    return b.split(b'\0', 1)[0].decode('ascii', errors='replace')

def altitude(v):
    return None if v == 0 else v * .5 - 1000

def decode(payload):
    if not payload or len(payload) > 228:
        raise DecodeError('Empty or oversized RID message')
    kind, version = payload[0] >> 4, payload[0] & 15
    if version > 2:
        raise DecodeError('Unsupported protocol version')
    if kind == 15:
        if len(payload) < 3 or payload[1] != 25 or not 1 <= payload[2] <= 9:
            raise DecodeError('Invalid message pack header')
        if len(payload) != 3 + 25 * payload[2]:
            raise DecodeError('Message pack length mismatch')
        result = []
        for i in range(payload[2]):
            msg = payload[3 + i * 25:28 + i * 25]
            if msg[0] >> 4 == 15:
                raise DecodeError('Nested message pack')
            if msg[0] & 15 != version:
                raise DecodeError('Mixed protocol versions')
            result.extend(decode(msg))
        return result
    if len(payload) != 25 or kind not in TYPES:
        raise DecodeError('Unknown type or invalid message length')
    d = {'type': TYPES[kind], 'type_code': kind, 'version': version,
         'raw_hex': payload.hex(), 'authentication': 'unverified', 'position_verified': False}
    if kind == 0:
        id_type = payload[1] >> 4
        d.update(id_type=id_type, id_type_name=ID_TYPES.get(id_type, 'Reserved'), ua_type=payload[1] & 15,
                 identifier=text(payload[2:22]) if id_type in (1, 2) else payload[2:22].hex())
        if not id_type:
            d['identifier'] = ''
    elif kind == 1:
        flags, direction, speed, vspeed = struct.unpack_from('<BBBb', payload, 1)
        lat, lon, baro, geo, height = struct.unpack_from('<iiHHH', payload, 5)
        if not -900000000 <= lat <= 900000000 or not -1800000000 <= lon <= 1800000000:
            raise DecodeError('Coordinates out of range')
        unknown_direction = direction == 181 and bool(flags & 2)
        if direction not in range(180) and not unknown_direction:
            raise DecodeError('Invalid direction')
        if not -124 <= vspeed <= 124 and vspeed != 126:
            raise DecodeError('Invalid vertical speed')
        ts = struct.unpack_from('<H', payload, 21)[0]
        d.update(status=flags >> 4, heading=None if unknown_direction else direction + (180 if flags & 2 else 0),
                 speed=None if speed == 255 and flags & 1 else speed * (.75 if flags & 1 else .25) + (63.75 if flags & 1 else 0),
                 vertical_speed=None if vspeed == 126 else vspeed * .5,
                 latitude=lat / 1e7, longitude=lon / 1e7, altitude_baro=altitude(baro),
                 altitude_geo=altitude(geo), height=altitude(height), height_reference='AGL' if flags & 4 else 'takeoff',
                 horizontal_accuracy=payload[19] & 15, vertical_accuracy=payload[19] >> 4,
                 speed_accuracy=payload[20] & 15, timestamp=None if ts == 65535 else ts / 10)
        d['position_available'] = (lat, lon) != (0, 0)
        if ts > 36000 and ts != 65535:
            raise DecodeError('Invalid location timestamp')
    elif kind == 2:
        page, auth_type = payload[1] & 15, payload[1] >> 4
        d.update(auth_type=auth_type, page=page, authentication='present-unverified')
        if page == 0:
            last, length = payload[2:4]
            if last > 15 or length > 17 + 23 * last:
                raise DecodeError('Invalid authentication page lengths')
            d.update(last_page=last, length=length, auth_timestamp=struct.unpack_from('<I', payload, 4)[0], data_hex=payload[8:].hex())
        else:
            d['data_hex'] = payload[2:].hex()
    elif kind == 3:
        d.update(description_type=payload[1], description=text(payload[2:25]))
    elif kind == 4:
        lat, lon, count, radius, ceiling, floor, category, geo, ts = struct.unpack_from('<iiHBHHBHI', payload, 2)
        if not -900000000 <= lat <= 900000000 or not -1800000000 <= lon <= 1800000000:
            raise DecodeError('Operator coordinates out of range')
        d.update(operator_location_type=payload[1] & 3, classification=payload[1] >> 2,
                 operator_latitude=lat / 1e7, operator_longitude=lon / 1e7, area_count=count,
                 area_radius=radius * 10, area_ceiling=altitude(ceiling), area_floor=altitude(floor),
                 category=category >> 4, eu_class=category & 15, operator_altitude=altitude(geo), system_timestamp=ts)
    elif kind == 5:
        d.update(operator_id_type=payload[1], operator_id=text(payload[2:22]))
    return [d]
