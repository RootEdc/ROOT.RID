"""Linux HCI receive path. Only passive scan configuration commands are sent.

No LE advertising, scan request, connection, injection or RF replay operations.
Requires CAP_NET_RAW/root and an idle controller. Powered state is restored.
"""
import asyncio
import contextlib
import socket
import struct
from scanner.power import powered

async def command(sock, opcode, params=b'', timeout=3):
    loop=asyncio.get_running_loop()
    await loop.sock_sendall(sock,b'\x01'+struct.pack('<HB',opcode,len(params))+params)
    deadline=loop.time()+timeout
    while True:
        data=await asyncio.wait_for(loop.sock_recv(sock,4096),max(.01,deadline-loop.time()))
        if len(data)>=7 and data[:2]==b'\x04\x0e' and struct.unpack_from('<H',data,4)[0]==opcode:
            if data[6]: raise RuntimeError(f'HCI command 0x{opcode:04x} failed: 0x{data[6]:02x}')
            return data[7:]
        if len(data)>=7 and data[:2]==b'\x04\x0f' and struct.unpack_from('<H',data,5)[0]==opcode:
            if data[3]: raise RuntimeError(f'HCI command 0x{opcode:04x} status: 0x{data[3]:02x}')
            return b''
        if loop.time()>=deadline:raise RuntimeError('HCI command timed out')

def scan_parameters(extended, coded=False):
    # scan_type=0 for every PHY: strictly passive, never sends SCAN_REQ.
    if extended:
        phys=5 if coded else 1
        return 0x2041,bytes([0,0,phys])+struct.pack('<BHH',0,0x30,0x30)*(2 if coded else 1)
    return 0x200b,struct.pack('<BHHBB',0,0x30,0x30,0,0)

async def receive(adapter,emit,status,stop):
    from pcap.tools import hci_events
    from dbus_fast import BusType,Message,MessageType
    from dbus_fast.aio import MessageBus
    if not adapter.startswith('hci') or not adapter[3:].isdigit():
        raise ValueError('HCI controller must have a name such as hci0')
    if not hasattr(socket,'AF_BLUETOOTH'):
        raise RuntimeError('Raw HCI requires Linux')
    bus=await MessageBus(bus_type=BusType.SYSTEM).connect()
    try:
        r=await bus.call(Message(destination='org.bluez',path='/org/bluez/'+adapter,interface='org.freedesktop.DBus.Properties',member='Get',signature='ss',body=['org.bluez.Adapter1','Discovering']))
        if r.message_type==MessageType.ERROR or r.body[0].value:
            raise RuntimeError('Bluetooth controller is busy or discovery state is unavailable')
    finally:bus.disconnect()
    async with powered(adapter,status):
        sock=socket.socket(socket.AF_BLUETOOTH,socket.SOCK_RAW,socket.BTPROTO_HCI)
        enabled=False;extended=False
        try:
            sock.bind((int(adapter[3:]),))
            # SOL_HCI=0, HCI_FILTER=2; command status/complete and LE Meta events.
            sock.setsockopt(0,2,struct.pack('<IIIHxx',1<<4,(1<<14)|(1<<15),1<<(62-32),0))
            sock.setblocking(False)
            features=await command(sock,0x2003)
            bits=int.from_bytes(features,'little')
            extended=bool(bits & (1<<12))
            status['ble_features']={'extended_advertising':extended,'le_coded_phy':bool(bits & (1<<11)),'raw_hex':features.hex()}
            opcode,params=scan_parameters(extended,bool(bits & (1<<11)))
            await command(sock,opcode,params)
            enable_opcode=0x2042 if extended else 0x200c
            await command(sock,enable_opcode,struct.pack('<BBHH',1,0,0,0) if extended else b'\x01\x00')
            enabled=True
            status['ble']=adapter+' passive HCI RX'+(' extended' if extended else ' legacy')
            loop=asyncio.get_running_loop()
            while not stop.is_set():
                try:data=await asyncio.wait_for(loop.sock_recv(sock,4096),1)
                except asyncio.TimeoutError:continue
                if len(data)>=4 and data[:2]==b'\x04\x3e':
                    status['ble_reports']=status.get('ble_reports',0)+1
                    try:
                        for event in hci_events(data,0,187):emit(event)
                    except ValueError:
                        status['ble_malformed']=status.get('ble_malformed',0)+1
        finally:
            if enabled:
                try:await command(sock,0x2042 if extended else 0x200c,struct.pack('<BBHH',0,0,0,0) if extended else b'\x00\x00')
                except Exception as exc:status['ble_scan_restore_error']=str(exc)
            sock.close()
