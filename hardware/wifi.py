"""Reversible monitor lease on an idle USB radio only; never change wlan0.

An associated USB radio is refused. NetworkManager ownership/link state are
saved and restored. No persistent NM config, driver or kernel changes.
"""
import json
from pathlib import Path
from hardware.diagnostics import run, monitor_interfaces

class MonitorLease:
    def __init__(self, requested=None, channel=6):
        self.requested,self.channel=requested,channel
        self.source=None;self.created=None;self.managed=None;self.was_up=False
        self.errors=[]
        self.disconnected=False
    def checked(self,args):
        r=run(args)
        if r['code']:
            raise RuntimeError(' '.join(args)+': '+r.get('stderr',r.get('error','failed')).strip())
        return r.get('stdout','')
    def candidates(self):
        if not Path('/sys/class/net').exists():return []
        return [p.name for p in Path('/sys/class/net').iterdir() if (p/'wireless').exists() and '/usb' in str((p/'device').resolve())]
    def __enter__(self):
        monitors=monitor_interfaces()
        if self.requested in monitors:return self.requested
        if not self.requested and monitors:return monitors[0]
        candidates=self.candidates()
        if self.requested:
            if self.requested not in candidates:raise RuntimeError('Selected Wi-Fi is not an existing monitor or an idle USB radio')
            candidates=[self.requested]
        for iface in candidates:
            if iface=='wlan0':continue
            addr=json.loads(self.checked(['ip','-json','address','show','dev',iface]))
            if any(a.get('scope')=='global' for row in addr for a in row.get('addr_info',[])):continue
            link=self.checked(['iw','dev',iface,'link'])
            if not link.strip().startswith('Not connected'):continue
            info=self.checked(['iw','dev',iface,'info'])
            phy=next((x.strip().split()[1] for x in info.splitlines() if x.strip().startswith('wiphy ')),None)
            if phy is None:continue
            capabilities=self.checked(['iw','phy','phy'+phy,'info'])
            if '* monitor' not in capabilities:continue
            if Path('/sys/class/net/rridmon').exists():raise RuntimeError('rridmon exists; select an existing monitor explicitly')
            self.source=iface;self.was_up='UP' in addr[0].get('flags',[])
            try:
                managed=run(['nmcli','-g','GENERAL.NM-MANAGED','device','show',iface])
                if managed['code']==0:
                    value=managed.get('stdout','').strip().lower()
                    if value not in ('yes','no'):raise RuntimeError('Unknown NetworkManager ownership state')
                    self.managed=value
                    if value=='yes':self.checked(['nmcli','device','set',iface,'managed','no'])
                # Explicitly idle USB only. Associated/default-route interfaces were excluded.
                self.checked(['ip','link','set',iface,'down'])
                self.checked(['iw','phy','phy'+phy,'interface','add','rridmon','type','monitor'])
                self.created='rridmon'
                self.checked(['ip','link','set',self.created,'up'])
                self.checked(['iw','dev',self.created,'set','channel',str(self.channel)])
                return self.created
            except Exception:
                self.__exit__(None,None,None)
                raise
        if self.requested:raise RuntimeError('USB radio is connected/busy or lacks monitor support; no interface changed')
        return None
    def __exit__(self,*args):
        operations=[]
        self.disconnected=bool(self.source and not Path('/sys/class/net',self.source).exists())
        if self.created and Path('/sys/class/net',self.created).exists():operations.append(['iw','dev',self.created,'del'])
        if self.source and not self.disconnected and self.was_up:operations.append(['ip','link','set',self.source,'up'])
        if self.source and not self.disconnected and self.managed=='yes':operations.append(['nmcli','device','set',self.source,'managed','yes'])
        for command in operations:
            r=run(command)
            if r['code']:self.errors.append({'command':command,'error':r.get('stderr',r.get('error'))})
        self.created=None;self.source=None
