#!/usr/bin/env python3
"""Exercise the real curses app in PTYs at small terminal sizes."""
import fcntl
import json
import os
import pty
import select
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def check(rows,cols):
    with tempfile.TemporaryDirectory() as state:
        master,slave=pty.openpty()
        fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',rows,cols,0,0))
        env=dict(os.environ,TERM='xterm-256color',ROOT_RID_HOME=state)
        process=subprocess.Popen([sys.executable,str(ROOT/'main.py'),'tui'],stdin=slave,stdout=slave,stderr=slave,env=env,close_fds=True)
        os.close(slave);out=bytearray()
        def drain(seconds):
            end=time.monotonic()+seconds
            while time.monotonic()<end:
                ready,_,_=select.select([master],[],[],.03)
                if ready:
                    try:out.extend(os.read(master,65536))
                    except OSError:break
        try:
            drain(.6)
            # Exercise user-requested physical navigation before visiting all modules.
            os.write(master,b'x\r');drain(.1);os.write(master,b'\x1b');drain(.1)
            os.write(master,b'fcz\r');drain(.1);os.write(master,b'\x1b');drain(.1)
            for i in range(1,8):
                os.write(master,str(i).encode());drain(.08)
                os.write(master,b'\x1b');drain(.08)
            os.write(master,b'2\r');drain(.1)
            os.write(master,b'mmmw');drain(.1)
            os.write(master,b'\x1bq');drain(.3)
            process.wait(timeout=5)
            assert process.returncode==0,(process.returncode,bytes(out[-2000:]))
            assert b'ROOT.RID' in out
            assert b'Traceback' not in out
            return {'rows':rows,'cols':cols,'exit':process.returncode,'output_bytes':len(out)}
        finally:
            if process.poll() is None:process.kill();process.wait()
            os.close(master)
if __name__=='__main__':print(json.dumps([check(r,c) for r,c in [(10,40),(14,53),(6,20),(3,10)]],indent=2))
