"""Temporary Bluetooth power/unblock lease. Never changes Wi-Fi rfkill state."""
import asyncio
import contextlib
from contextlib import asynccontextmanager
from pathlib import Path
from hardware.diagnostics import run

class RfkillLease:
    def __init__(self, adapter, status):
        self.adapter, self.status = adapter, status
        self.changed = None

    def acquire(self):
        for rf in Path('/sys/class/rfkill').glob('rfkill*'):
            if (rf/'type').read_text().strip() != 'bluetooth' or (rf/'name').read_text().strip() != self.adapter:
                continue
            if (rf/'hard').read_text().strip() == '1':
                raise RuntimeError('Bluetooth hardware blocked; enable it on the device')
            if (rf/'soft').read_text().strip() == '1':
                index = rf.name.removeprefix('rfkill')
                if not index.isdigit():raise RuntimeError('Invalid Bluetooth rfkill index')
                result = run(['rfkill','unblock',index])
                if result['code']:
                    raise RuntimeError('Cannot enable Bluetooth; run ROOT.RID with sudo: '+result.get('stderr',result.get('error','')))
                self.changed = index
                self.status['ble'] = self.adapter+' enabling passive BLE'
            return

    def restore(self):
        if self.changed is not None:
            index, self.changed = self.changed, None
            node = Path('/sys/class/rfkill/rfkill'+index)
            if not node.exists():
                self.status['ble_restore_note'] = 'Bluetooth controller disconnected'
                return
            if (node/'type').read_text().strip() != 'bluetooth' or (node/'name').read_text().strip() != self.adapter:
                self.status['ble_restore_error'] = 'Controller changed during scan; rfkill untouched'
                return
            result = run(['rfkill','block',index])
            if result['code']:
                self.status['ble_restore_error'] = result.get('stderr',result.get('error','rfkill restore failed'))

async def settled_thread(fn):
    task = asyncio.create_task(asyncio.to_thread(fn))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        with contextlib.suppress(Exception):await task
        raise

class BlueZError(RuntimeError):
    def __init__(self,name,body):
        self.name=name
        detail='; '.join(str(x) for x in body if x)
        super().__init__(name+(': '+detail if detail else ''))

async def set_power(call, interface, variant, enabled):
    # rfkill signals and BlueZ HCI initialization are asynchronous. A property
    # setter can return InProgress/Busy with an empty body immediately after unblock.
    for attempt in range(8):
        try:
            reply=await call('Get','ss',[interface,'Powered'])
            if reply.body[0].value == enabled:return
            await call('Set','ssv',[interface,'Powered',variant('b',enabled)])
            return
        except BlueZError as exc:
            if exc.name not in ('org.bluez.Error.InProgress','org.bluez.Error.Busy','org.bluez.Error.Failed') or attempt==7:
                raise
            await asyncio.sleep(min(.1*(attempt+1),.5))

@asynccontextmanager
async def powered(adapter, status):
    from dbus_fast import BusType, Message, MessageType, Variant
    from dbus_fast.aio import MessageBus
    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    lease = RfkillLease(adapter,status)
    path, interface = '/org/bluez/'+adapter, 'org.bluez.Adapter1'
    async def call(member, signature, body):
        reply = await bus.call(Message(destination='org.bluez',path=path,interface='org.freedesktop.DBus.Properties',member=member,signature=signature,body=body))
        if reply.message_type == MessageType.ERROR:
            raise BlueZError(reply.error_name,reply.body)
        return reply
    changed = False
    try:
        reply = await call('Get','ss',[interface,'Powered'])
        original = reply.body[0].value
        await settled_thread(lease.acquire)
        changed = not original
        if changed:
            await set_power(call,interface,Variant,True)
        yield
    finally:
        try:
            if changed:
                await set_power(call,interface,Variant,False)
        except Exception as exc:
            status['ble_restore_error'] = str(exc)
        finally:
            try:
                await settled_thread(lease.restore)
            finally:
                bus.disconnect()
