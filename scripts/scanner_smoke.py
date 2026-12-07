#!/usr/bin/env python3
"""Exercise real curses result navigation with explicitly synthetic observations.
No receiver starts; fixtures stay in a temporary state directory.
"""
import fcntl
import json
import os
import pty
import select
import struct
import subprocess
import sys
import tempfile
import termios
import time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def check():
    with tempfile.TemporaryDirectory() as tmp:
        snapshot=Path(tmp)/'view.json'
        code="""import json,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from ui.tui import App
from simulator.engine import Engine,DEFAULT
original_init=App.__init__
def seeded(app,*args):
    original_init(app,*args)
    scenario=dict(DEFAULT,drones=[dict(DEFAULT['drones'][0],id=f'LABDRONE{i:012d}',transports=['wifi-beacon']) for i in range(20)])
    for event in Engine(scenario).step():app.live.accept(event)
    for track in app.live.tracks.values():
        track['matches']=[dict(kind='exact',manufacturer='FixtureMaker',model='Lab model',source='Synthetic fixture',confidence='low',updated='2026-12-07')]
App.__init__=seeded
original_render=App.render
def observed(app):
    original_render(app)
    d={'menu':app.menu,'selected':app.selected,'view':app.scan_view,'cursor':app.scan_cursor,'offset':app.offset,'horizontal':app.horizontal,'live_radio_started':app.scanning}
    if not app.menu and app.selected==0:d['lines']=app.lines()
    target=Path(sys.argv[2]);temp=target.with_suffix('.tmp');temp.write_text(json.dumps(d));temp.replace(target)
App.render=observed
from main import main
raise SystemExit(main(['tui']))
"""
        master,slave=pty.openpty()
        fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',10,40,0,0))
        env=dict(os.environ,TERM='xterm-256color',ROOT_RID_HOME=tmp)
        process=subprocess.Popen([sys.executable,'-c',code,str(ROOT),str(snapshot)],stdin=slave,stdout=slave,stderr=slave,env=env,close_fds=True)
        os.close(slave);out=bytearray()
        def drain(seconds):
            end=time.monotonic()+seconds
            while time.monotonic()<end:
                ready,_,_=select.select([master],[],[],.02)
                if ready:
                    try:out.extend(os.read(master,65536))
                    except OSError:break
        def current():return json.loads(snapshot.read_text()) if snapshot.exists() else {}
        def wait(predicate,label):
            deadline=time.monotonic()+10
            while time.monotonic()<deadline:
                drain(.05)
                if predicate(current()):return current()
                if process.poll() is not None:break
            raise AssertionError((label,current(),bytes(out[-2000:])))
        def key(value):os.write(master,value)
        try:
            wait(lambda d:d.get('menu'),'startup');key(b'1')
            first=wait(lambda d:not d.get('menu') and d.get('selected')==0,'scanner list')
            assert 'LAB DATA' in first['lines'][0]
            assert 'LABDRONE000000000000' in first['lines'][1]
            assert 'LABDRONE000000000001' in first['lines'][3]
            key(b'x');wait(lambda d:d.get('cursor')==1,'select second')
            key(b'\r');detail=wait(lambda d:d.get('view')=='details','details')
            assert 'ID: LABDRONE000000000001' in detail['lines']
            key(b'xx');wait(lambda d:d.get('offset',0)>=2,'detail scroll')
            key(b'c');wait(lambda d:d.get('horizontal')==4,'detail pan right')
            key(b'z');wait(lambda d:d.get('horizontal')==0,'detail pan left')
            key(b'\x1b');wait(lambda d:d.get('view')=='list' and not d.get('menu'),'back to results')
            key(b'xxxx');page=wait(lambda d:d.get('cursor')==5,'next page')
            assert '5-6/20' in page['lines'][-1]
            key(b'v');wait(lambda d:d.get('view')=='status','receiver status')
            key(b'\x1b');wait(lambda d:d.get('view')=='list','results again')
            key(b'\x1b');wait(lambda d:d.get('menu'),'menu')
            assert not current()['live_radio_started']
            key(b'q');deadline=time.monotonic()+8
            while process.poll() is None and time.monotonic()<deadline:drain(.05)
            assert process.poll()==0,(process.poll(),bytes(out[-2000:]))
            assert b'Traceback' not in out
            return {'terminal':'40x10','synthetic_fixture_signals':20,'two_readable_cards':True,'selection_and_paging':True,'details_and_scroll':True,'status_and_back':True,'live_radio_started':False,'exit':0}
        finally:
            if process.poll() is None:process.kill();process.wait()
            os.close(master)
if __name__=='__main__':print(json.dumps(check(),indent=2))
