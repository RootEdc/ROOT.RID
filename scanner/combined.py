import asyncio
import contextlib
import logging
from scanner import wifi, hci
from hardware.diagnostics import monitor_interfaces

class Scanner:
    def __init__(self, tracker, config):
        self.tracker, self.config = tracker, config
        self.queue = asyncio.Queue(maxsize=config['queue_size'])
        self.stop = asyncio.Event()
        self.status = {'wifi': 'off', 'ble': 'off', 'dropped': 0}
        self.tasks = []
        self.lease = None

    def emit(self, event):
        try:
            self.queue.put_nowait(event)
        except asyncio.QueueFull:
            self.status['dropped'] += 1

    async def supervise(self, name, fn, interface):
        delay = 1
        while not self.stop.is_set():
            try:
                await fn(interface, self.emit, self.status, self.stop)
                if not self.stop.is_set():
                    raise RuntimeError('Receiver stopped')
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logging.getLogger('root-rid.scanner').warning('%s: %s',name,exc)
                self.status[name] = str(exc)
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(self.stop.wait(), delay)
                delay = min(delay * 2, 30)

    async def consume(self):
        while not self.stop.is_set() or not self.queue.empty():
            try:
                event = await asyncio.wait_for(self.queue.get(), .25)
                self.tracker.accept(event)
                self.queue.task_done()
            except asyncio.TimeoutError:
                self.tracker.expire()
                self.tracker.store.flush()

    @staticmethod
    def wifi_wait_status():
        from pathlib import Path
        for state in Path('/sys/class/udc').glob('*/state'):
            try:
                if state.read_text().strip() == 'configured':
                    return 'ADB mode: USB-SW right for Wi-Fi'
            except OSError:
                pass
        return 'waiting for idle USB/monitor interface'

    async def run_wifi(self):
        from hardware.wifi import MonitorLease
        delay=1
        while not self.stop.is_set():
            lease=None
            try:
                interface=self.config.get('wifi_interface')
                if self.config.get('auto_usb_monitor',True):
                    lease=MonitorLease(interface,self.config.get('wifi_channel',6))
                    setup=asyncio.create_task(asyncio.to_thread(lease.__enter__))
                    try:
                        interface=await asyncio.shield(setup)
                    except asyncio.CancelledError:
                        # Thread setup must finish before cleanup; cancellation cannot stop a thread.
                        with contextlib.suppress(Exception):await setup
                        raise
                elif not interface:
                    interfaces=await asyncio.to_thread(monitor_interfaces)
                    interface=interfaces[0] if interfaces else None
                if interface:
                    await wifi.receive(interface,self.emit,self.status,self.stop)
                else:
                    self.status['wifi']=self.wifi_wait_status()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logging.getLogger('root-rid.scanner').warning('wifi: %s',exc)
                self.status['wifi']=f'{type(exc).__name__}: {exc}'
            finally:
                if lease:
                    await asyncio.to_thread(lease.__exit__,None,None,None)
                    if lease.disconnected:self.status['wifi_disconnects']=self.status.get('wifi_disconnects',0)+1
                    if lease.errors:self.status['wifi_restore_errors']=lease.errors
            if not self.stop.is_set():
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(self.stop.wait(),delay)
                delay=min(delay*2,10)

    async def start(self):
        self.tasks.append(asyncio.create_task(self.run_wifi()))
        adapter = self.config.get('ble_adapter')
        if adapter:
            self.tasks.append(asyncio.create_task(self.supervise('ble', hci.receive, adapter)))
        self.tasks.append(asyncio.create_task(self.consume()))

    async def close(self):
        self.stop.set()
        # Stop radios first, then drain the bounded queue before ending the session.
        for task in self.tasks[:-1]:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tracker.close()
