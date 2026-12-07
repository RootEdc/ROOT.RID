#!/usr/bin/env python3
"""Wait for host USB, then test the normal automatic Scanner with restoration."""
import asyncio,json,os,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from hardware.wifi import MonitorLease
from hardware.diagnostics import diagnose,run
from main import open_store
from core.config import load
from core.tracker import Tracker
from scanner.combined import Scanner
OUT=Path('/tmp/root-rid-usb-scan-test.json')
def write(d):
    tmp=OUT.with_suffix('.tmp');tmp.write_text(json.dumps(d,indent=2));tmp.replace(OUT)
async def test(report,seconds):
    cfg={**load(),'wifi_interface':None,'auto_usb_monitor':True,'wifi_channel':6}
    store=open_store();tracker=Tracker(store,cfg,'live-usb-integration');scanner=Scanner(tracker,cfg)
    blocked=any((rf/'type').read_text().strip()=='bluetooth' and (rf/'soft').read_text().strip()=='1' for rf in Path('/sys/class/rfkill').glob('rfkill*'))
    if blocked:run(['rfkill','unblock','bluetooth'])
    started=time.monotonic();cpu=time.process_time()
    try:
        await scanner.start();await asyncio.sleep(seconds)
    finally:
        await scanner.close()
        if blocked:run(['rfkill','block','bluetooth'])
        report.update(status=scanner.status,statistics=dict(tracker.stats),duration=time.monotonic()-started,cpu_seconds=time.process_time()-cpu)
        store.close()
def main():
    seconds=float(sys.argv[1]) if len(sys.argv)>1 else 60
    report={'phase':'waiting USB host','started':time.time()};write(report)
    deadline=time.monotonic()+240
    while time.monotonic()<deadline:
        if MonitorLease().candidates():
            report['before']=diagnose();report['phase']='scanning';write(report)
            try:asyncio.run(test(report,seconds))
            except Exception as exc:report['error']=repr(exc)
            report['after']=diagnose();report['phase']='complete';report['ended']=time.time();write(report);return
        time.sleep(2)
    report['phase']='timeout';write(report)
if __name__=='__main__':main()
