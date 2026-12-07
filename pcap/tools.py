"""Streaming PCAP/PCAPNG reader, receive-only capture and local replay.

DLT_USER0 (147) stores ROOT.RID's marked JSON reception envelope, including
synthetic provenance. DLT 105/127 and HCI H4 187/201 support external captures.
"""
import asyncio
import json
import socket
import struct
import time
from core.events import Reception
from scanner.wifi import parse_frame
from scanner.ble import service_event

MAX_PACKET = 1024 * 1024
LAB_MAGIC = b'ROOT.RID/1\0'

class CaptureError(ValueError):
    pass

def exact(f, size):
    data = f.read(size)
    if len(data) != size:
        raise CaptureError('Truncated capture')
    return data

def read_packets(path):
    with open(path, 'rb') as f:
        magic = exact(f, 4)
        if magic == b'\x0a\x0d\x0d\x0a':
            yield from read_pcapng(f, magic)
            return
        formats = {b'\xd4\xc3\xb2\xa1': ('<', 1e6), b'\xa1\xb2\xc3\xd4': ('>', 1e6),
                   b'\x4d\x3c\xb2\xa1': ('<', 1e9), b'\xa1\xb2\x3c\x4d': ('>', 1e9)}
        if magic not in formats:
            raise CaptureError('Unsupported capture magic')
        endian, scale = formats[magic]
        major, minor, _, _, snap, link = struct.unpack(endian + 'HHIIII', exact(f, 20))
        if (major, minor) != (2, 4) or snap > MAX_PACKET:
            raise CaptureError('Invalid PCAP header')
        while True:
            header = f.read(16)
            if not header:
                break
            if len(header) != 16:
                raise CaptureError('Truncated packet header')
            sec, frac, caplen, original = struct.unpack(endian + 'IIII', header)
            if caplen > min(snap, MAX_PACKET) or caplen > original or frac >= scale:
                raise CaptureError('Invalid packet lengths or timestamp')
            yield sec + frac / scale, link & 0xffff, exact(f, caplen)

def read_pcapng(f, first):
    endian, interfaces = '<', []
    header = first
    while header:
        if len(header) != 4:
            raise CaptureError('Truncated PCAPNG block')
        rawlen = exact(f, 4)
        if header == b'\x0a\x0d\x0d\x0a':
            bom = exact(f, 4)
            if bom not in (b'\x4d\x3c\x2b\x1a', b'\x1a\x2b\x3c\x4d'):
                raise CaptureError('Invalid PCAPNG byte order')
            endian = '<' if bom[0] == 0x4d else '>'
            length = struct.unpack(endian + 'I', rawlen)[0]
            if length < 28 or length > MAX_PACKET + 65536 or length % 4:
                raise CaptureError('Invalid section length')
            rest = exact(f, length - 12)
            if struct.unpack(endian + 'I', rest[-4:])[0] != length:
                raise CaptureError('PCAPNG section trailer mismatch')
            interfaces = []
        else:
            kind = struct.unpack(endian + 'I', header)[0]
            length = struct.unpack(endian + 'I', rawlen)[0]
            if length < 12 or length > MAX_PACKET + 65536 or length % 4:
                raise CaptureError('Invalid PCAPNG block length')
            raw = exact(f, length - 8)
            if struct.unpack(endian + 'I', raw[-4:])[0] != length:
                raise CaptureError('PCAPNG block trailer mismatch')
            body = raw[:-4]
            if kind == 1:
                if len(body) < 8:
                    raise CaptureError('Short interface block')
                link, _, snap = struct.unpack_from(endian + 'HHI', body)
                resolution, offset = 1e6, 8
                while offset + 4 <= len(body):
                    code, size = struct.unpack_from(endian + 'HH', body, offset)
                    offset += 4
                    if offset + size > len(body):
                        raise CaptureError('Invalid interface option')
                    if code == 9 and size == 1:
                        val = body[offset]
                        resolution = 2 ** (val & 127) if val & 128 else 10 ** val
                    elif code == 14:
                        raise CaptureError('PCAPNG timestamp offset not supported')
                    offset += (size + 3) & ~3
                    if code == 0:
                        break
                interfaces.append((link, snap, resolution))
                if len(interfaces) > 1024:
                    raise CaptureError('Too many capture interfaces')
            elif kind == 6:
                if len(body) < 20:
                    raise CaptureError('Short enhanced packet')
                interface, hi, lo, size, original = struct.unpack_from(endian + 'IIIII', body)
                if interface >= len(interfaces):
                    raise CaptureError('Unknown capture interface')
                link, snap, resolution = interfaces[interface]
                if size > min(snap or MAX_PACKET, MAX_PACKET) or size > original or 20 + size > len(body):
                    raise CaptureError('Invalid enhanced packet size')
                yield ((hi << 32) | lo) / resolution, link, body[20:20 + size]
            elif kind in (2, 3):
                raise CaptureError('Obsolete/simple PCAPNG packet blocks not supported')
        header = f.read(4)

class Writer:
    def __init__(self, path, linktype=147):
        self.file = open(path, 'wb')
        self.file.write(struct.pack('<IHHIIII', 0xa1b2c3d4, 2, 4, 0, 0, MAX_PACKET, linktype))
    def packet(self, timestamp, payload):
        if len(payload) > MAX_PACKET:
            raise CaptureError('Oversized packet')
        sec = int(timestamp)
        usec = min(999999, max(0, round((timestamp - sec) * 1e6)))
        self.file.write(struct.pack('<IIII', sec, usec, len(payload), len(payload)) + payload)
    def event(self, event):
        self.packet(event.timestamp, LAB_MAGIC + json.dumps(event.as_dict()).encode())
    def close(self):
        self.file.close()
    def __enter__(self):
        return self
    def __exit__(self, *args):
        self.close()

def ad_events(data, address, rssi, timestamp, extended):
    offset = 0
    while offset < len(data):
        size = data[offset]
        if not size:
            break
        end = offset + size + 1
        if end > len(data):
            raise CaptureError('Truncated BLE AD')
        if data[offset + 1:offset + 4] == b'\x16\xfa\xff':
            yield service_event(data[offset + 4:end], address, rssi, timestamp, extended)
        offset = end

def hci_events(data, timestamp, link):
    if link == 201:
        if len(data) < 4:
            raise CaptureError('Truncated HCI direction')
        data = data[4:]
    if len(data) < 4 or data[:2] != b'\x04\x3e':
        return
    if len(data) != data[2] + 3:
        raise CaptureError('HCI event length mismatch')
    if data[3] not in (2, 13):
        return
    if len(data) < 5:
        raise CaptureError('Truncated LE meta event')
    extended, count, offset = data[3] == 13, data[4], 5
    for _ in range(count):
        header = 24 if extended else 9
        if offset + header > len(data):
            raise CaptureError('Truncated advertising report')
        if extended:
            flags = struct.unpack_from('<H', data, offset)[0]
            address = data[offset + 3:offset + 9][::-1].hex(':')
            rssi = struct.unpack_from('b', data, offset + 13)[0]
            size = data[offset + 23]
            start = offset + 24
            # Fragment reassembly is not implemented: never decode partial reports.
            if (flags >> 5) & 3:
                offset = start + size
                if offset > len(data):
                    raise CaptureError('Truncated extended advertising fragment')
                continue
        else:
            address = data[offset + 2:offset + 8][::-1].hex(':')
            size, start = data[offset + 8], offset + 9
            if start + size >= len(data):
                raise CaptureError('Truncated legacy report RSSI')
            rssi = struct.unpack_from('b', data, start + size)[0]
        if start + size > len(data):
            raise CaptureError('Truncated advertising data')
        yield from ad_events(data[start:start + size], address, None if rssi == 127 else rssi, timestamp, extended and not bool(flags & 0x10) if extended else False)
        offset = start + size + (0 if extended else 1)

def events(path, counters=None):
    counters = counters if counters is not None else {}
    for ts, link, data in read_packets(path):
        counters['packets'] = counters.get('packets', 0) + 1
        try:
            if link == 147 and data.startswith(LAB_MAGIC):
                event = Reception.from_dict(json.loads(data[len(LAB_MAGIC):]))
                yield event
            elif link in (105, 127):
                yield from parse_frame(data, link, ts)
            elif link in (187, 201):
                yield from hci_events(data, ts, link)
            else:
                raise CaptureError('Unsupported capture linktype: ' + str(link))
        except (ValueError, KeyError, TypeError) as exc:
            counters['errors'] = counters.get('errors', 0) + 1
            counters['last_error'] = str(exc)

async def capture(interface, output, duration):
    # Only use a pre-existing monitor interface. No tcpdump child, no shell.
    from hardware.diagnostics import monitor_interfaces
    if interface not in await asyncio.to_thread(monitor_interfaces):
        raise RuntimeError('Capture requires an already configured monitor interface')
    sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(3))
    count = 0
    try:
        sock.bind((interface, 0))
        sock.setblocking(False)
        deadline, loop = time.monotonic() + duration, asyncio.get_running_loop()
        with Writer(output, 127) as writer:
            while time.monotonic() < deadline:
                try:
                    data = await asyncio.wait_for(loop.sock_recv(sock, 65535), min(1, max(.01, deadline - time.monotonic())))
                except asyncio.TimeoutError:
                    continue
                try:
                    if parse_frame(data):
                        writer.packet(time.time(), data)
                        count += 1
                except ValueError:
                    pass
    finally:
        sock.close()
    return count
