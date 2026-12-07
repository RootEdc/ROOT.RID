#!/usr/bin/env python3
"""Finite physical BLE passive-receive soak, preserving the initial rfkill block."""
import asyncio,json,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from main import open_store
from core.config import load
from core.tracker import Tracker
from scanner.combined import Scanner
from hardware.diagnostics import run,rss_mb
OUT=Path('/tmp/root-rid-ble-endurance.json')
def write(d):
    p=OUT.with_suffix('.tmp');p.write_text(json.dumps(d,indent=2));p.replace(OUT)
async def test(seconds):
    store=open_store();cfg={**load(),'auto_usb_monitor':False,'wifi_interface':None}
    tracker=Tracker(store,cfg,'live-ble-endurance');scanner=Scanner(tracker,cfg)
    blocked=any((rf/'type').read_text().strip()=='bluetooth' and (rf/'soft').read_text().strip()=='1' for rf in Path('/sys/class/rfkill').glob('rfkill*'))
    report={'phase':'starting','requested_seconds':seconds,'initial_rfkill_soft_blocked':blocked,'rss_start_mb':rss_mb()}
    if blocked:run(['rfkill','unblock','bluetooth'])
    started=time.monotonic();cpu=time.process_time()
    try:
        await scanner.start()
        while time.monotonic()-started<seconds:
            report.update(phase='receiving',elapsed=time.monotonic()-started,status=dict(scanner.status),rss_mb=rss_mb())
            write(report);await asyncio.sleep(1)
    finally:
        await scanner.close()
        if blocked:run(['rfkill','block','bluetooth'])
        report.update(phase='complete',elapsed=time.monotonic()-started,cpu_seconds=time.process_time()-cpu,status=dict(scanner.status),statistics=dict(tracker.stats),rss_end_mb=rss_mb(),integrity_check=store.conn.execute('PRAGMA integrity_check').fetchone()[0])
        store.close();write(report)
if __name__=='__main__':asyncio.run(test(float(sys.argv[1]) if len(sys.argv)>1 else 300))
