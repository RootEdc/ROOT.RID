#!/usr/bin/env python3
import json
import random
import subprocess
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from simulator.engine import location, basic, pack
from decoder.astm import decode
rng=random.Random(44)
for i in range(500):
    raw=pack([basic('ROOTLAB000000000001'),location(rng.uniform(-89,89),rng.uniform(-179,179),rng.uniform(0,10000),rng.uniform(0,254.25),rng.uniform(0,359),rng.uniform(0,3599.8))])
    reference=json.loads(subprocess.check_output([sys.argv[1],raw.hex()],text=True))
    py=decode(raw)[1]
    assert reference['location_valid'],reference
    for k in ('latitude','longitude','speed','height'):
        assert abs(py[k]-reference[k])<1e-5,(k,py,reference)
    assert py['heading']==reference['heading']
print('PASS: 500 randomized location packs agree with pinned OpenDroneID C decoder')

raw=bytes.fromhex(subprocess.check_output([sys.argv[1],'--sentinels'],text=True))
d=decode(raw)[0]
for key in ('heading','speed','vertical_speed','altitude_geo','height','timestamp'):
    assert d[key] is None,(key,d)
for speed in (0,63.5,63.75,64.5,254.25):
    raw=location(52,21,30,speed,0,10)
    d=decode(raw)[0];ref=json.loads(subprocess.check_output([sys.argv[1],raw.hex()],text=True))
    assert d['speed']==ref['speed'],(speed,d,ref)
print('PASS: C-encoded unknown sentinels and horizontal speed boundaries')
