#!/usr/bin/env python3
"""Render README artwork from the actual TUI using synthetic local fixtures.

Development-only dependency: Pillow. No radio receiver or GUI framework starts.
These are rendered previews, not photographs or evidence of live RID reception.
"""
import curses
import json
import sys
import tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image,ImageDraw,ImageFont
from core.config import DEFAULTS
from database.store import Store
from simulator.engine import Engine,DEFAULT
from ui.tui import App
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'docs/assets'
BG='#050c0a';PANEL='#091711';GREEN='#79ffad';MUTED='#91b6a1';LINE='#244d39';WHITE='#effff4'

def font(size):
    paths=['/System/Library/Fonts/Menlo.ttc','/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf','/usr/share/fonts/truetype/liberation2/LiberationMono-Regular.ttf']
    path=next((p for p in paths if Path(p).exists()),None)
    return ImageFont.truetype(path,size) if path else ImageFont.load_default(size=size)

class Grid:
    def getmaxyx(self):return 10,40
    def erase(self):self.rows=[[' ']*40 for _ in range(10)];self.attrs=[[0]*40 for _ in range(10)]
    def addnstr(self,y,x,text,n,attr):
        for i,c in enumerate(str(text)[:n]):
            if x+i<40:self.rows[y][x+i]=c;self.attrs[y][x+i]=attr
    def refresh(self):pass

def terminal(grid,title):
    cw,ch,pad=18,34,32
    image=Image.new('RGB',(40*cw+pad*2,10*ch+136),BG);d=ImageDraw.Draw(image)
    d.rounded_rectangle((1,1,image.width-2,image.height-2),radius=18,outline=LINE,width=2,fill=PANEL)
    d.ellipse((26,24,38,36),fill=GREEN);d.text((52,18),title,font=font(19),fill=WHITE)
    d.line((25,57,image.width-25,57),fill=LINE,width=1)
    for y,row in enumerate(grid.rows):
        for x,c in enumerate(row):
            left,top=pad+x*cw,76+y*ch
            reverse=bool(grid.attrs[y][x]&curses.A_REVERSE)
            if reverse:d.rectangle((left,top,left+cw,top+ch),fill=GREEN)
            d.text((left,top+2),c,font=font(28),fill=BG if reverse else GREEN)
    d.text((pad,image.height-37),'Rendered TUI preview / synthetic local data',font=font(16),fill=MUTED)
    return image

def build():
    OUT.mkdir(parents=True,exist_ok=True)
    grid=Grid()
    with tempfile.TemporaryDirectory() as tmp:
        store=Store(Path(tmp)/'demo.db')
        rules=json.loads((ROOT/'data/identification.json').read_text())+json.loads((ROOT/'data/oui.json').read_text())
        store.import_rules(rules)
        app=App(grid,store,DEFAULTS)
        try:
            app.menu=True;app.render();terminal(grid,'ROOT.RID / main menu').save(OUT/'menu.png')
            scenario=dict(DEFAULT,drones=[dict(DEFAULT['drones'][0],id=f'LABDRONE{i:012d}',transports=['wifi-beacon']) for i in range(3)])
            for e in Engine(scenario).step():app.live.accept(e)
            for track in app.live.tracks.values():
                track['matches']=[dict(kind='exact',manufacturer='LAB',model='Research Quad',source='Synthetic illustration',confidence='low',updated='2026-12-07')]
            app.menu=False;app.selected=0;app.render()
            scan=terminal(grid,'SCANNER / compact signal cards');scan.save(OUT/'scanner.png')
            app.selected=1
            scenario=dict(DEFAULT,drones=[dict(DEFAULT['drones'][0],id=f'LABDRONE{i:012d}') for i in range(20)])
            app.engine=Engine(scenario)
            for _ in range(5):app.sim_packets+=len(app.engine.step())
            app.busy=True;app.render();terminal(grid,'SIMULATOR / 20 local aircraft').save(OUT/'simulator.png')
        finally:
            app.live.close()
            if app.lab:app.lab.close()
            store.close()
    hero=Image.new('RGB',(1640,690),BG);d=ImageDraw.Draw(hero)
    for x in range(0,1640,40):d.line((x,0,x,690),fill='#0a1c13')
    for y in range(0,690,40):d.line((0,y,1640,y),fill='#0a1c13')
    d.rounded_rectangle((30,30,1610,660),radius=28,fill=BG,outline=LINE,width=2)
    d.text((78,78),'root.edc / Linux field research',font=font(20),fill=MUTED)
    d.text((70,135),'ROOT.RID',font=font(84),fill=GREEN)
    d.text((80,258),'Remote ID research toolkit',font=font(27),fill=WHITE)
    d.text((80,304),'Built for CardputerZero',font=font(25),fill=MUTED)
    d.text((80,346),'Passive reception. Local laboratory.',font=font(22),fill=MUTED)
    for y,label in [(420,'01  Wi-Fi + BLE signal scanner'),(468,'02  1 / 5 / 10 / 20 drone simulator'),(516,'03  Protocol lab + PCAP + SQLite')]:
        d.text((82,y),label,font=font(23),fill=GREEN)
    d.text((82,600),'v1.0.2   /   Python   /   MIT',font=font(19),fill=MUTED)
    panel=scan.resize((744,452),Image.Resampling.LANCZOS)
    hero.paste(panel,(815,118));hero.save(OUT/'hero.png')
    # Code-native diagram: all simulator/replay arrows stop at the local decoder.
    svg='''<svg xmlns="http://www.w3.org/2000/svg" width="1400" height="400" viewBox="0 0 1400 400">
<rect width="1400" height="400" rx="24" fill="#050c0a"/>
<g fill="#091711" stroke="#244d39" stroke-width="2"><rect x="40" y="60" width="300" height="90" rx="14"/><rect x="40" y="240" width="300" height="90" rx="14"/><rect x="480" y="130" width="340" height="140" rx="14"/><rect x="980" y="60" width="370" height="90" rx="14"/><rect x="980" y="240" width="370" height="90" rx="14"/></g>
<g fill="none" stroke="#79ffad" stroke-width="3"><path d="M340 105 H405 V175 H480"/><path d="M340 285 H405 V225 H480"/><path d="M820 175 H900 V105 H980"/><path d="M820 225 H900 V285 H980"/></g>
<g font-family="monospace" text-anchor="middle" fill="#79ffad" font-size="25"><text x="190" y="98">Wi-Fi / BLE</text><text x="190" y="278">Simulator / PCAP</text><text x="650" y="188">RID decoder</text><text x="1165" y="98">Curses TUI</text><text x="1165" y="278">SQLite</text></g>
<g font-family="monospace" text-anchor="middle" fill="#91b6a1" font-size="18"><text x="190" y="126">passive reception</text><text x="190" y="306">local synthetic / replay data</text><text x="650" y="222">bounded queue + tracker</text><text x="1165" y="126">cards / details / analysis</text><text x="1165" y="306">candidates / history / exports</text><text x="700" y="375">Broadcast content and identification matches remain unverified.</text></g></svg>'''
    (OUT/'architecture.svg').write_text(svg)
    print('Rendered:',', '.join(p.name for p in sorted(OUT.iterdir())))
if __name__=='__main__':build()
