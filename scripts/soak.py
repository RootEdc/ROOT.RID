#!/usr/bin/env python3
"""Bounded simultaneous receive-queue and history stress test without radio emission."""
import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from core.config import DEFAULTS
from core.tracker import Tracker
from core.events import Reception
from database.store import Store
from scanner.combined import Scanner
from simulator.engine import basic,location,pack
from hardware.diagnostics import rss_mb

async def test(seconds):
    with tempfile.TemporaryDirectory() as tmp:
        store=Store(Path(tmp)/'soak.db')
        cfg={**DEFAULTS,'max_tracks':128,'queue_size':64,'inactive_seconds':2}
        tracker=Tracker(store,cfg,'synthetic-soak');scanner=Scanner(tracker,cfg)
        consumer=asyncio.create_task(scanner.consume())
        before=rss_mb();started=time.monotonic();cpu=time.process_time();sent=0;peak=before
        try:
            while time.monotonic()-started<seconds:
                for i in range(96):
                    # Cycle identities to prove bounded track/dedup storage under churn.
                    n=sent%2048
                    msg=pack([basic(f'ROOTLAB{n:013d}'),location(52,21,30,5,0,sent%3500)])
                    scanner.emit(Reception(msg,f'02:00:00:{n>>16:02x}:{n>>8&255:02x}:{n&255:02x}', 'wifi-beacon' if sent%2 else 'ble-extended',synthetic=True));sent+=1
                peak=max(peak,rss_mb());await asyncio.sleep(.02)
            scanner.stop.set();await consumer
            store.flush()
            result={'duration_seconds':time.monotonic()-started,'cpu_seconds':time.process_time()-cpu,'offered_events':sent,
                    'status':scanner.status,'decoded':dict(tracker.stats),'tracks':len(tracker.tracks),'dedup_entries':len(tracker.seen),
                    'rss_start_mb':before,'rss_peak_mb':peak,'rss_end_mb':rss_mb(),'events_on_disk':store.stats()['events']}
            assert len(tracker.tracks)<=128 and len(tracker.seen)<=128*12
            assert scanner.queue.empty()
            assert store.conn.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            return result
        finally:
            scanner.stop.set()
            if not consumer.done():consumer.cancel();await asyncio.gather(consumer,return_exceptions=True)
            tracker.close();store.close()
if __name__=='__main__':print(json.dumps(asyncio.run(test(float(sys.argv[1]) if len(sys.argv)>1 else 60)),indent=2))
