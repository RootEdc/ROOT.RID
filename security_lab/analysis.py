"""Offline decoder robustness and protocol/identity consistency analyses."""
from collections import Counter
import math
import random
import resource
import struct
import time
from decoder.astm import decode, DecodeError
from simulator.engine import Engine, pack, basic, location

def inspect(payload):
    messages = decode(payload)
    findings = []
    auth = [m for m in messages if m['type_code'] == 2]
    if not auth:
        findings.append('No authentication message; broadcast authenticity unverified')
    else:
        pages = [m['page'] for m in auth]
        if len(set(pages)) != len(pages):
            findings.append('Duplicate authentication page numbers')
        zero = next((m for m in auth if m['page'] == 0), None)
        if not zero or set(pages) != set(range(zero['last_page'] + 1)):
            findings.append('Incomplete authentication page set')
        findings.append('Authentication bytes present; no trusted cryptographic identity established')
    for m in messages:
        if m['type_code'] == 0 and m.get('id_type') == 1:
            result = validate_serial(m['identifier'])
            if not result['valid_format']:
                findings.append('Serial does not satisfy CTA-2063 layout check')
        if m['type_code'] == 1 and not m['position_available']:
            findings.append('Zero coordinate placeholder; no usable position')
        if m['type_code'] == 1 and m['status'] == 1 and (m.get('speed') or 0) > 10:
            findings.append('Ground status conflicts with high claimed speed')
    return {'messages': messages, 'findings': findings, 'authentication': 'unverified'}

def validate_serial(serial):
    import re
    match = re.fullmatch(r'([A-Z0-9]{4})([1-9A-F])([A-HJ-NP-Z0-9]+)', serial)
    valid = bool(match and len(match[3]) == int(match[2], 16))
    return {'identifier': serial, 'valid_format': valid, 'authenticity': 'unverified',
            'note': 'Format check only; no manufacturer allocation or ownership verification'}

def distance(a, b):
    lat1, lat2 = math.radians(a['latitude']), math.radians(b['latitude'])
    dlat = lat2 - lat1
    dlon = math.radians(b['longitude'] - a['longitude'])
    x = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 6371000 * 2 * math.asin(min(1, math.sqrt(max(0, x))))

def telemetry_anomalies(receptions, max_speed=120):
    last, findings = {}, []
    for e in receptions:
        for m in decode(e.payload):
            if m['type_code'] != 1 or not m['position_available']:
                continue
            key = (e.synthetic, e.source, e.transport)
            if key in last:
                before, ts = last[key]
                dt = e.timestamp - ts
                if dt <= 0:
                    findings.append({'source': e.source, 'issue': 'non-increasing reception time'})
                elif distance(before, m) / dt > max_speed:
                    findings.append({'source': e.source, 'issue': 'claimed position jump', 'implied_speed': distance(before, m) / dt})
            last[key] = (m, e.timestamp)
    return findings

def fuzz(iterations=10000, seed=7):
    if not 1 <= iterations <= 1000000:
        raise ValueError('Fuzz iterations must be 1..1000000')
    rng = random.Random(seed)
    corpus = [e.payload for e in Engine().step()]
    counts = Counter()
    started = time.perf_counter()
    for i in range(iterations):
        data = bytearray(rng.choice(corpus))
        action = rng.randrange(4)
        if action == 0:
            data = data[:rng.randrange(len(data) + 1)]
        elif action == 1:
            data.extend(rng.randbytes(rng.randrange(260)))
        else:
            for _ in range(rng.randrange(1, 6)):
                data[rng.randrange(len(data))] = rng.randrange(256)
        try:
            decode(bytes(data))
            counts['accepted'] += 1
        except DecodeError:
            counts['rejected'] += 1
        # Any other exception is a real test failure, never silently counted as rejection.
    return {**counts, 'iterations': iterations, 'seconds': time.perf_counter() - started, 'seed': seed}

def benchmark(iterations=50000):
    if not 1 <= iterations <= 1000000:
        raise ValueError('Benchmark iterations must be 1..1000000')
    sample = pack([basic('ROOTLAB000000000001'), location(52, 21, 30, 5, 270, 10)])
    started, cpu = time.perf_counter(), time.process_time()
    for _ in range(iterations):
        decode(sample)
    seconds = time.perf_counter() - started
    return {'packs': iterations, 'messages': iterations * 2, 'seconds': seconds,
            'packs_per_second': iterations / seconds, 'cpu_seconds': time.process_time() - cpu,
            'peak_rss_native_units': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            'scope': 'local decoder only; not RF capacity or Cardputer performance'}

def cpbs_session_test():
    # The real upstream Ed25519 session layer, entirely in memory.
    # BBS04 group verification/authority opening is a separate native dependency.
    from vendor.cpbs.crypto.session import SessionKey
    from vendor.cpbs.protocol.framing import build_heartbeat, parse_heartbeat, build_pack, parse_pack, KIND_DATA
    key, wrong = SessionKey(), SessionKey()
    now = 220000000
    heartbeat = build_heartbeat(key, b'LOCAL-UNTRUSTED-CORE', now)
    parsed = parse_heartbeat(heartbeat)
    data = build_pack(key, 1, KIND_DATA, b'', [], now)
    parsed_pack = parse_pack(data)
    changed = heartbeat[:-1] + bytes([heartbeat[-1] ^ 1])
    return {'heartbeat_signature_valid': parsed.verify(key.pk), 'wrong_key_rejected': not parsed.verify(wrong.pk),
            'tamper_rejected': not parse_heartbeat(changed).verify(key.pk),
            'data_signature_valid': parsed_pack.verify(key.pk), 'session_id_bound': parsed_pack.session_id == key.session_id,
            'identity_authenticated': False, 'group_core_verified': False,
            'limitation': 'Ed25519 session tests only. Full CPBS BBS04 enrollment, group signatures and opening require libgroupsig and trusted group keys; not implemented in ROOT.RID.'}

def cpbs_heartbeat_inspect(payload):
    header = struct.Struct('<4sB19sIH')
    if len(payload) < header.size + 64:
        raise DecodeError('Truncated CPBS heartbeat')
    magic, version, sid, ts, size = header.unpack_from(payload)
    if magic != b'CPBS' or version != 1 or len(payload) != header.size + size + 64:
        raise DecodeError('Invalid CPBS heartbeat')
    return {'session_id': sid.hex(), 'timestamp': ts, 'core_length': size, 'signature_present': True,
            'authentication': 'present-unverified', 'group_core_verified': False}
