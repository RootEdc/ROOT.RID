"""Passive NAN attribute parser adapted from dump3411/wifi_feeder.py (MIT).
Copyright (c) 2026 Daniel Smith. See licenses/dump3411-MIT.txt.
Local changes: strict action selector and length checks. No NAN publisher.
"""
import hashlib
import struct
SERVICE_ID = hashlib.sha256(b'org.opendroneid.remoteid').digest()[:6]

def extract(body):
    if body[:6] != b'\x04\x09\x50\x6f\x9a\x13':
        return None
    for start in (6, 7):
        offset = start
        while offset + 3 <= len(body):
            kind, size = body[offset], struct.unpack_from('<H', body, offset + 1)[0]
            end = offset + 3 + size
            if end > len(body):
                break
            if kind == 3:
                payload = descriptor(body[offset + 3:end])
                if payload is not None:
                    return payload
            offset = end
    return None

def descriptor(sda):
    if len(sda) < 9 or sda[:6] != SERVICE_ID:
        return None
    control, offset = sda[8], 9
    if control & 64:
        offset += 2
    for mask in (4, 8):
        if control & mask:
            if offset >= len(sda):
                return None
            offset += 1 + sda[offset]
    if not control & 16 or offset >= len(sda):
        return None
    size = sda[offset]
    offset += 1
    if size < 2 or offset + size > len(sda):
        return None
    return sda[offset + 1:offset + size]
