#!/usr/bin/env python3
"""Bounded USB host-mode test. Run on Cardputer before toggling USB-SW.

Never changes wlan0 or the kernel. Creates a temporary monitor interface only
on an idle USB wireless PHY advertising monitor support; always removes it.
"""
import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from hardware.diagnostics import diagnose,run
from main import open_store
from core.config import load
from core.tracker import Tracker
from scanner.combined import Scanner

OUT=Path('/tmp/root-rid-usb-probe.json')

def write(report):
    tmp=OUT.with_suffix('.tmp');tmp.write_text(json.dumps(report,indent=2));tmp.replace(OUT)

def usb_wireless():
    found=[]
    for p in Path('/sys/class/net').iterdir():
        if (p/'wireless').exists() and '/usb' in str((p/'device').resolve()):
            found.append(p.name)
    return found

async def test(interface,report):
    address=run(['/usr/sbin/ip','-json','address','show','dev',interface])
    report['usb_interface']=interface
    if address['code'] or any(a.get('scope')=='global' for row in json.loads(address['stdout']) for a in row.get('addr_info',[])):
        report['monitor_skip']='USB interface has a global address or address state is unknown'
        return
    info=run(['/usr/sbin/iw','dev',interface,'info'])
    report['interface_info']=info
    phy=next((line.strip().split()[1] for line in info.get('stdout','').splitlines() if line.strip().startswith('wiphy ')),None)
    if phy is None:
        report['monitor_skip']='No PHY for USB interface';return
    capabilities=run(['/usr/sbin/iw','phy','phy'+phy,'info'])
    report['usb_phy']=capabilities
    if '* monitor' not in capabilities.get('stdout',''):
        report['monitor_skip']='USB driver does not advertise monitor mode';return
    name='rridmon'
    if Path('/sys/class/net/'+name).exists():
        report['monitor_skip']='Temporary interface name already exists';return
    added=run(['/usr/sbin/iw','phy','phy'+phy,'interface','add',name,'type','monitor'])
    report['monitor_create']=added
    if added['code']:return
    try:
        report['monitor_up']=run(['/usr/sbin/ip','link','set',name,'up'])
        report['monitor_channel']=run(['/usr/sbin/iw','dev',name,'set','channel','6'])
        cfg={**load(),'wifi_interface':name}
        store=open_store();tracker=Tracker(store,cfg,'hardware-usb-smoke');scanner=Scanner(tracker,cfg)
        blocked=any((rf/'type').read_text().strip()=='bluetooth' and (rf/'soft').read_text().strip()=='1' for rf in Path('/sys/class/rfkill').glob('rfkill*'))
        if blocked:report['bluetooth_unblock']=run(['/usr/sbin/rfkill','unblock','bluetooth'])
        try:
            await scanner.start();await asyncio.sleep(30)
        finally:
            await scanner.close()
            if blocked:report['bluetooth_restore']=run(['/usr/sbin/rfkill','block','bluetooth'])
            report['scan']={'status':scanner.status,'statistics':dict(tracker.stats),'tracks':list(tracker.tracks.values())}
            store.close()
    finally:
        report['monitor_remove']=run(['/usr/sbin/iw','dev',name,'del'])

def main():
    report={'started':time.time(),'status':'waiting for USB host mode','before':diagnose()};write(report)
    deadline=time.monotonic()+240
    last_usb=''
    while time.monotonic()<deadline:
        usb=run(['lsusb']).get('stdout','')
        if usb!=last_usb:
            report['usb']=usb;write(report);last_usb=usb
        interfaces=usb_wireless()
        if interfaces:
            report['status']='testing USB wireless';write(report)
            try:asyncio.run(test(interfaces[0],report))
            except Exception as exc:report['error']=repr(exc)
            report['after']=diagnose();report['status']='complete';report['ended']=time.time();write(report);return
        # A USB adapter without a wireless driver is still a useful diagnostic result.
        if any('Realtek' in line or '0bda:' in line for line in usb.splitlines()):
            time.sleep(8)
            if not usb_wireless():
                report['status']='USB adapter detected but no wireless interface';report['after']=diagnose();write(report);return
        time.sleep(2)
    report['status']='timeout waiting for USB wireless';write(report)
if __name__=='__main__':main()
