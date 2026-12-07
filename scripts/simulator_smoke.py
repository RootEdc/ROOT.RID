#!/usr/bin/env python3
"""Drive the real curses event loop and keyboard; inspect state at render boundaries."""
import fcntl
from contextlib import closing
import json
import os
import pty
import select
import sqlite3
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
        state=Path(tmp);snapshot=state/'view.json'
        # Observation only: production render/event processing still runs unmodified.
        code="""import json,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from ui.tui import App
original=App.render
def observed(app):
    original(app)
    engine=app.engine
    d={'menu':app.menu,'selected':app.selected,'busy':app.busy,'tick':engine.tick,'mode':engine.state[0]['mode'],'latitude':engine.state[0]['latitude'],'longitude':engine.state[0]['longitude'],'offset':app.offset,'help':app.sim_help,'notice':app.notice,'drone_count':len(engine.state),'count_selection':app.sim_count_selection}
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
            wait(lambda d:d.get('menu'),'startup')
            key(b'2');wait(lambda d:d.get('selected')==1 and not d.get('menu'),'open simulator')
            key(b'\r');wait(lambda d:d.get('busy') and d.get('tick',0)>=1,'start')
            key(b'\r');paused=wait(lambda d:not d.get('busy'),'pause');drain(1.1)
            assert current()['tick']==paused['tick'],'paused simulation advanced'
            key(b'4');wait(lambda d:d.get('mode')=='manual','manual mode')
            lat=current()['latitude'];key(b'f');wait(lambda d:d.get('latitude',0)>lat,'F north')
            lon=current()['longitude'];key(b'c');wait(lambda d:d.get('longitude',0)>lon,'C east')
            lat=current()['latitude'];key(b'x');wait(lambda d:d.get('latitude',90)<lat,'X south')
            lon=current()['longitude'];key(b'z');wait(lambda d:d.get('longitude',180)<lon,'Z west')
            saved=state/'saved.json';key(b's');drain(.3);key(str(saved).encode()+b'\r')
            wait(lambda d:saved.exists(),'save scenario')
            assert json.loads(saved.read_text())['drones'][0]['mode']=='manual'
            before=current();key(b'p');wait(lambda d:(state/'simulation-preview.pcap').exists(),'PCAP preview')
            assert current()['tick']==before['tick'],'preview advanced simulation'
            key(b'\r');wait(lambda d:d.get('tick',0)>before['tick'],'resume')
            key(b'\r');wait(lambda d:not d.get('busy'),'pause again')
            for count,index in ((1,0),(5,1),(10,2),(20,3)):
                key(b'n');chooser=wait(lambda d:d.get('count_selection') is not None,'count chooser')
                steps=(index-chooser['count_selection'])%4
                if steps:key(b'x'*steps)
                wait(lambda d:d.get('count_selection')==index,'select count')
                key(b'\r');wait(lambda d:d.get('count_selection') is None and d.get('drone_count')==count,'apply count')
                key(b'\r');wait(lambda d:d.get('tick',0)>=1,'run selected count')
                key(b'\r');wait(lambda d:not d.get('busy'),'pause selected count')
            key(b'n');wait(lambda d:d.get('count_selection') is not None,'open cancel test')
            key(b'\x1b');wait(lambda d:d.get('count_selection') is None and not d.get('menu'),'cancel without leaving simulator')
            key(b'?');wait(lambda d:d.get('help'),'help')
            key(b'x');wait(lambda d:d.get('offset',0)>0,'help scroll')
            key(b'\x1b');wait(lambda d:d.get('menu'),'back');key(b'q')
            deadline=time.monotonic()+8
            while process.poll() is None and time.monotonic()<deadline:drain(.05)
            assert process.poll() is not None,('exit timeout',current(),bytes(out[-2000:]))
            process.wait(timeout=1)
            assert process.returncode==0,(process.returncode,bytes(out[-2000:]))
            assert b'Traceback' not in out
            with closing(sqlite3.connect(state/'root-rid.db')) as db:
                count=db.execute("SELECT count(*) FROM events JOIN sessions ON sessions.id=events.session WHERE mode='synthetic-tui'").fetchone()[0]
                bad=db.execute("SELECT count(*) FROM events WHERE json_extract(data,'$.event.synthetic')!=1").fetchone()[0]
            assert count>0 and bad==0,(count,bad)
            return {'terminal':'40x10','start_pause_resume':True,'manual_FXZC':True,'save_json':True,'preview_without_step':True,'help_scroll':True,'selected_counts':[1,5,10,20],'count_cancel':True,'decoded_synthetic_history_events':count,'exit':process.returncode}
        finally:
            if process.poll() is None:process.kill();process.wait()
            os.close(master)
if __name__=='__main__':print(json.dumps(check(),indent=2))
