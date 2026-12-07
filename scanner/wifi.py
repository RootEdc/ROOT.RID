"""Receive-only 802.11 parser and Linux AF_PACKET backend.

Requires an already configured monitor interface. Never changes an interface,
channel, routing table or kernel configuration; safe for an SSH session.
"""
import asyncio
import socket
import struct
import shutil
import subprocess
from core.events import Reception
from scanner.nan import extract as extract_nan

def radiotap(data):
    if len(data) < 8 or data[0] != 0:
        raise ValueError('Invalid radiotap')
    size, present = struct.unpack_from('<HI', data, 2)
    if not 8 <= size <= len(data):
        raise ValueError('Truncated radiotap')
    offset, word = 8, present
    while word & (1 << 31):
        if offset + 4 > size:
            raise ValueError('Truncated present bitmap')
        word = struct.unpack_from('<I', data, offset)[0]
        offset += 4
    rssi, channel, flags = None, None, 0
    for bit, align, length in [(0, 8, 8), (1, 1, 1), (2, 1, 1), (3, 2, 4), (4, 2, 2), (5, 1, 1)]:
        if not present & (1 << bit):
            continue
        offset = (offset + align - 1) & ~(align - 1)
        if offset + length > size:
            raise ValueError('Truncated radiotap field')
        if bit == 1:
            flags = data[offset]
        if bit == 3:
            freq = struct.unpack_from('<H', data, offset)[0]
            if freq == 2484:
                channel = 14
            elif 2412 <= freq <= 2472:
                channel = (freq - 2407) // 5
            elif 5000 <= freq < 5925:
                channel = (freq - 5000) // 5
            elif 5955 <= freq <= 7115:
                channel = (freq - 5950) // 5
        if bit == 5:
            rssi = struct.unpack_from('b', data, offset)[0]
        offset += length
    return size, rssi, channel, flags

def parse_frame(data, linktype=127, timestamp=0, synthetic=False):
    rssi, channel, flags = None, None, 0
    if linktype == 127:
        size, rssi, channel, flags = radiotap(data)
        data = data[size:]
        if flags & 0x40:  # BADFCS
            return []
        if flags & 0x10:
            if len(data) < 4:
                raise ValueError('Truncated FCS')
            data = data[:-4]
    elif linktype != 105:
        raise ValueError('Expected IEEE802.11 or radiotap linktype')
    if len(data) < 24:
        raise ValueError('Truncated management header')
    if data[0] & 15 or data[1] & 0x40:
        return []
    subtype = data[0] >> 4
    source = ':'.join(f'{v:02x}' for v in data[10:16])
    body = data[24:]
    payloads = []
    if subtype == 8:
        if len(body) < 12:
            raise ValueError('Truncated beacon')
        offset = 12
        while offset + 2 <= len(body):
            kind, size = body[offset:offset + 2]
            end = offset + 2 + size
            if end > len(body):
                raise ValueError('Truncated information element')
            info = body[offset + 2:end]
            if kind == 221 and info[:4] == b'\xfa\x0b\xbc\x0d' and len(info) >= 6:
                payloads.append(info[5:])
            if kind == 3 and size == 1 and channel is None:
                channel = info[0]
            offset = end
        transport = 'wifi-beacon'
    elif subtype == 13:
        payload = extract_nan(body)
        if payload is not None:
            payloads.append(payload)
        transport = 'wifi-nan'
    else:
        return []
    return [Reception(p, source, transport, timestamp, rssi, channel, synthetic) for p in payloads]

async def receive(interface, emit, status, stop):
    if not hasattr(socket, 'AF_PACKET'):
        raise RuntimeError('Live Wi-Fi requires Linux AF_PACKET')
    result = await asyncio.to_thread(subprocess.run, [shutil.which('iw') or '/usr/sbin/iw', 'dev', interface, 'info'], capture_output=True, text=True, timeout=5)
    if result.returncode or 'type monitor' not in result.stdout:
        raise RuntimeError('Select an already configured monitor interface; no interface changed')
    sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(3))
    try:
        sock.bind((interface, 0))
        sock.setblocking(False)
        status['wifi'] = interface + ' RX'
        loop = asyncio.get_running_loop()
        while not stop.is_set():
            try:
                data = await asyncio.wait_for(loop.sock_recv(sock, 65535), 1)
            except asyncio.TimeoutError:
                continue
            status['wifi_frames']=status.get('wifi_frames',0)+1
            try:
                for event in parse_frame(data):
                    emit(event)
            except ValueError:
                status['wifi_malformed'] = status.get('wifi_malformed', 0) + 1
    finally:
        sock.close()
