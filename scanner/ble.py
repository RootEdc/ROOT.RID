"""BlueZ passive scan through optional Bleak. No advertising or active probes."""
import asyncio
from core.events import Reception
UUID = '0000fffa-0000-1000-8000-00805f9b34fb'

def service_event(data, address, rssi=None, timestamp=0, extended=None, synthetic=False):
    if len(data) < 3 or data[0] != 0x0d:
        raise ValueError('Invalid RID BLE service header')
    payload = data[2:]
    # A pack establishes extended format; a single message does not establish legacy PHY.
    transport = 'ble-extended' if extended is True or payload[0] >> 4 == 15 else ('ble-legacy' if extended is False else 'ble-unknown-phy')
    return Reception(payload, address, transport, timestamp, rssi, None, synthetic)

async def receive(adapter, emit, status, stop):
    from bleak import BleakScanner
    def callback(device, adv):
        data = adv.service_data.get(UUID)
        if data is not None:
            try:
                emit(service_event(bytes(data), device.address, adv.rssi))
            except ValueError:
                status['ble_malformed'] = status.get('ble_malformed', 0) + 1
    # BlueZ passive scanning requires an OrPatterns filter. Monitor all service-data ADs;
    # callback then enforces RID UUID + app code. No fallback to active scanning.
    scanner = BleakScanner(detection_callback=callback, adapter=adapter, scanning_mode='passive',
                           bluez={'or_patterns': [(0, 0x16, b'\xfa\xff')]})
    from scanner.power import powered
    async with powered(adapter, status), scanner:
        status['ble'] = adapter + ' passive RX'
        while not stop.is_set():
            await asyncio.sleep(.2)
