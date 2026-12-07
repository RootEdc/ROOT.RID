"""Keyboard-only adaptive curses TUI; sanitized, clipped rendering for tiny displays."""
import asyncio
import curses
import json
import time
from pathlib import Path
from core.config import ROOT, state_dir, save, DEFAULTS, validate
from core.tracker import Tracker
from hardware.diagnostics import rss_mb, diagnose
from scanner.combined import Scanner
from simulator.engine import Engine, load as load_scenario, save as save_scenario
from security_lab.analysis import fuzz, benchmark, cpbs_session_test, inspect
from database.store import export
from ui.scanner_view import card, details, radio_state

SIMULATOR_COUNTS = (1, 5, 10, 20)

MENU = ['SCANNER', 'SIMULATOR', 'SECURITY LAB', 'PCAP TOOLS', 'DRONE DATABASE', 'HISTORY', 'SETTINGS', 'EXIT']

def clean(value):
    return ''.join(c if 32 <= ord(c) < 127 else '?' for c in str(value))

def put(screen, y, x, value, attr=0):
    h, w = screen.getmaxyx()
    if 0 <= y < h and 0 <= x < w - 1:
        try:
            screen.addnstr(y, x, clean(value), max(0, w - x - 1), attr)
        except curses.error:
            pass

def page_lines(lines, height, offset):
    height = max(1, height)
    offset = max(0, min(offset, max(0, len(lines) - height)))
    return lines[offset:offset + height], offset

class App:
    def __init__(self, screen, store, cfg):
        self.screen, self.store, self.cfg = screen, store, cfg
        self.menu, self.selected, self.offset = True, 0, 0
        self.horizontal = 0
        self.running, self.notice = True, ''
        self.live = Tracker(store, cfg, 'live-tui')
        self.scanner, self.scanning = Scanner(self.live, cfg), False
        self.scan_view = 'list'
        self.scan_key = None
        self.scan_cursor = 0
        self.engine, self.lab = Engine(), None
        self.sim_help = False
        self.sim_preview = []
        self.sim_packets = 0
        self.sim_count_selection = None
        self.sim_count_was_running = False
        self.report, self.last_step = [], 0
        self.history_filters = {}
        self.pcpath = ''
        self.match_lines = []
        self.busy = False

    def lines(self):
        module = MENU[self.selected]
        if module == 'SCANNER':
            if self.scan_view == 'details':
                return details(self.live.tracks.get(self.scan_key))
            if self.scan_view == 'status':
                lines=['RECEIVER STATUS','S starts or stops reception']
                for key,value in self.scanner.status.items():
                    lines.append(f'{key}: {value}')
                lines += ['Decoder: '+str(dict(self.live.stats))]
                return lines
            if self.scan_view == 'collisions':
                return ['DUPLICATE ID CANDIDATES']+self.report
            if self.scan_view == 'help':
                return ['UNVERIFIED radio observations','List F/X: select signal','Enter/C: open details',
                        'S: start/stop reception','List Z/Esc: return to menu','Details Z/C pan, Esc back','V: receiver status','I: duplicate ID candidates',
                        'W=Wi-Fi beacon, N=Wi-Fi NAN','B4=BLE legacy, B5=BLE extended','Model matches are candidates',
                        'One aircraft can use several radios']
            return [line for line,attr in self.scanner_rows(self.screen.getmaxyx()[0]-4,self.screen.getmaxyx()[1]-1)]
        if module == 'SIMULATOR':
            if self.sim_count_selection is not None:
                return ['DRONE COUNT - FXZC select'] + [
                    ('> ' if i==self.sim_count_selection else '  ')+str(count)+(' drone' if count==1 else ' drones')
                    for i,count in enumerate(SIMULATOR_COUNTS)] + ['Enter apply | Esc cancel']
            engine = self.engine
            modes = '/'.join(dict.fromkeys(d.get('mode','static').upper() for d in engine.state))
            total = engine.scenario.get('steps',30)
            status = 'RUN' if self.busy else ('DONE' if engine.tick >= total else 'PAUSED')
            lines = [f'{status} {modes} {engine.tick}/{total} N:{len(engine.state)} RX:{self.sim_packets}']
            if self.sim_help:
                return lines + ['LOCAL ONLY: no radio emission',
                    'Enter start/pause/restart', 'M cycle mode; 1..4 select mode',
                    '1 static 2 random 3 path 4 manual', 'Manual: F north X south',
                    'Z west C east', 'N choose 1/5/10/20; +/- height', '[ ] speed; L load JSON',
                    'S save JSON; P preview PCAP', 'R raw packet view; ? close help',
                    'Arrows scroll; Esc menu']
            for i, d in enumerate(engine.state,1):
                lines += [f"{d['latitude']:.6f} {d['longitude']:.6f}",
                          f"H:{d.get('height',30):g}m V:{d.get('speed',5):g}m/s #{i}"]
            lines += ['Enter run N count M mode ? help', 'LOCAL ONLY | FXZC in manual']
            return lines + self.report
        if module == 'SECURITY LAB':
            return ['U offline fuzz | B benchmark', 'K CPBS session signatures', 'I protocol/auth analysis (hex)', 'D duplicate ID synthetic test', 'T telemetry anomaly PCAP'] + self.report
        if module == 'PCAP TOOLS':
            return ['O open PCAP/PCAPNG', 'ENTER offline replay | J JSON', 'V CSV | T filter to local PCAP', 'P passive Wi-Fi capture', 'Input: ' + self.pcpath] + self.report
        if module == 'DRONE DATABASE':
            return ['ENTER search serial / MAC', 'U import rules JSON | A FAA DB', 'B backup | R stats | U import', 'G update FAA (internet)', 'Matches are NOT authentication'] + self.match_lines + self.report
        if module == 'HISTORY':
            return ['R refresh | T filters | J JSON', 'V CSV | P apply retention', 'D delete (confirmation required)', 'Sessions ' + str(self.store.conn.execute('SELECT count(*) FROM sessions').fetchone()[0]), str(self.history_filters)] + self.report
        if module == 'SETTINGS':
            return ['ENTER edit setting | R diagnostic', 'D defaults | V version', 'Idle USB only; wlan0 is protected'] + [f'{k}: {v}' for k, v in self.cfg.items()] + self.report
        return []

    def scanner_keys(self):
        return sorted(self.live.tracks,key=lambda key:(self.live.tracks[key]['first_seen'],self.live.tracks[key]['source'],self.live.tracks[key]['transport']))

    def scanner_selection(self):
        keys=self.scanner_keys()
        if not keys:
            self.scan_key=None
            self.scan_cursor=0
            return keys,0
        if self.scan_key in keys:
            self.scan_cursor=keys.index(self.scan_key)
        else:
            self.scan_cursor=min(self.scan_cursor,len(keys)-1)
            self.scan_key=keys[self.scan_cursor]
        return keys,self.scan_cursor

    def scanner_rows(self,height,width):
        keys,index=self.scanner_selection()
        prefix='RUN' if self.scanning else 'STOPPED'
        lab=any(t.get('synthetic') for t in self.live.tracks.values())
        rows=[(f'{prefix} {len(keys)} signals | '+('LAB DATA' if lab else 'UNVERIFIED'),curses.A_BOLD)]
        if not keys:
            status=self.scanner.status
            wifi=status['wifi']
            if 'ADB mode' in wifi:wifi='WAIT - USB-SW -> right'
            rows += [('Wi-Fi: '+wifi,0),('BLE: '+status['ble'],0),
                     (f"Frames W:{status.get('wifi_frames',0)} B:{status.get('ble_reports',0)}",0),
                     ('No Remote ID received yet',0)]
            return rows[:max(1,height)]
        per_page=max(1,(height-1)//2)
        start=(index//per_page)*per_page
        end=min(len(keys),start+per_page)
        for key in keys[start:end]:
            first,second=card(self.live.tracks[key],width,key==self.scan_key)
            rows += [(first,curses.A_REVERSE if key==self.scan_key else 0),(second,0)]
        if len(rows)<height:rows.append((f'{start+1}-{end}/{len(keys)}  V status  ? help',0))
        return rows[:max(1,height)]

    def render(self):
        s = self.screen
        s.erase()
        h, w = s.getmaxyx()
        put(s, 0, 0, 'ROOT.RID 1.0 | ' + ('MENU' if self.menu else MENU[self.selected]), curses.A_BOLD)
        if h < 5 or w < 12:
            put(s, 1, 0, 'Resize / Q exit')
        elif self.menu:
            visible = max(1, h - 4)
            start = max(0, min(self.selected - visible + 1, len(MENU) - visible))
            for i, label in enumerate(MENU[start:start + visible], start):
                put(s, 1 + i - start, 0, f'{i+1}. {label}', curses.A_REVERSE if i == self.selected else 0)
        elif self.selected==0 and self.scan_view=='list':
            for i,(line,attr) in enumerate(self.scanner_rows(h-4,w-1)):
                put(s,i+1,0,line,attr)
        else:
            lines, self.offset = page_lines(self.lines(), h - 4, self.offset)
            for i, line in enumerate(lines):
                put(s, i + 1, 0, line[self.horizontal:])
        if h >= 4:
            hint='FXZC Enter Esc Q R'
            if not self.menu and self.selected==0:
                hint=('F/X select Enter details S scan' if self.live.tracks else 'Enter/S scan V status ? help') if self.scan_view=='list' else 'FX scroll ZC pan Esc back S scan'
            if not self.menu and self.selected==1:
                hint='FXZC choose Enter apply Esc cancel' if self.sim_count_selection is not None else 'Enter run N count M mode ? help'
            put(s, h - 3, 0, self.notice or hint)
            status = f"W:{radio_state(self.scanner.status['wifi']) if self.scanning else 'OFF'} B:{radio_state(self.scanner.status['ble']) if self.scanning else 'OFF'} Sig:{len(self.live.tracks)} DB:{self.store.conn.execute('SELECT count(*) FROM rules').fetchone()[0]}"
            put(s, h - 2, 0, status)
            put(s, h - 1, 0, f"RAM {rss_mb()}M | {'SYNTH' if self.selected == 1 and not self.menu else 'LIVE' if self.scanning else 'IDLE'}")
        s.refresh()

    async def prompt(self, label):
        value = ''
        while True:
            self.render()
            h, w = self.screen.getmaxyx()
            put(self.screen, max(0, h - 3), 0, ' ' * max(0, w - 1))
            put(self.screen, max(0, h - 3), 0, label + ': ' + value)
            self.screen.refresh()
            ch = self.screen.getch()
            if ch in (10, 13): return value.strip()
            if ch == 27: return None
            if ch in (curses.KEY_BACKSPACE, 127, 8): value = value[:-1]
            elif 32 <= ch < 127 and len(value) < 1024: value += chr(ch)
            await asyncio.sleep(.03)

    def show(self, value):
        self.report = json.dumps(value, indent=2).splitlines()
        self.offset = 0

    def advance_simulator(self, now=None):
        now = time.monotonic() if now is None else now
        if self.menu or self.selected != 1 or not self.busy:
            return
        if now - self.last_step < self.engine.scenario.get('interval',1.):
            return
        if self.engine.tick >= self.engine.scenario.get('steps',30):
            self.busy = False
            return
        try:
            events = self.engine.step()
            if not self.lab:
                self.lab = Tracker(self.store,self.cfg,'synthetic-tui')
            for event in events:
                self.lab.accept(event)
            self.sim_preview = events
            self.sim_packets += len(events)
            if self.engine.tick >= self.engine.scenario.get('steps',30):
                self.busy = False
        except Exception as exc:
            self.busy = False
            self.notice = clean(f'Simulator error: {exc}')
        self.last_step = now

    def set_simulator_mode(self, mode):
        for d in self.engine.state:
            d['mode'] = mode
            if mode == 'waypoint' and not d.get('waypoints'):
                d['waypoints'] = [[d['latitude'],d['longitude']], [min(89,d['latitude']+.001),min(179,d['longitude']+.001)]]
        self.report = []

    def set_simulator_count(self, count):
        if count not in SIMULATOR_COUNTS:
            raise ValueError('Choose 1, 5, 10 or 20 drones')
        scenario=self.engine.snapshot()
        drones=json.loads(json.dumps(scenario['drones'][:count]))
        used={d['id'] for d in drones}
        serial=0
        while len(drones)<count:
            identifier=f'ROOTLAB{serial:013d}'
            serial+=1
            if identifier in used:continue
            used.add(identifier)
            drones.append(dict(drones[0],id=identifier))
        scenario['drones']=drones
        self.engine=Engine(scenario)
        self.busy=False
        self.sim_packets=0
        self.sim_preview=[]
        if self.lab:
            self.lab.close()
            self.lab=None
        self.report=[]
        self.offset=0
        self.horizontal=0
        self.notice=f'{count} drones selected. Enter starts'

    async def action(self, key):
        from pcap.tools import events, Writer, capture
        from main import replay
        module = MENU[self.selected]
        if module == 'SCANNER':
            self.notice=''
            if key==ord('s') or (key in (10,13) and self.scan_view=='list' and not self.live.tracks):
                if self.scanning:
                    await self.scanner.close()
                    self.scanning=False
                    warnings=any(self.scanner.status.get(name) for name in ('wifi_restore_errors','ble_restore_error','ble_scan_restore_error'))
                    self.notice='Stopped; restore warning - V status' if warnings else 'Stopped; last results kept'
                else:
                    if self.live.closed:
                        self.live=Tracker(self.store,self.cfg,'live-tui')
                        self.scanner=Scanner(self.live,self.cfg)
                        self.scan_key=None
                        self.scan_cursor=0
                    await self.scanner.start()
                    self.scanning=True
                    self.notice=''
                return
            if key==27:
                if self.scan_view=='list':self.menu=True
                else:self.scan_view='list'
                self.offset=0;self.horizontal=0;self.report=[]
            elif key==ord('?'):
                self.scan_view='list' if self.scan_view=='help' else 'help'
                self.offset=0;self.horizontal=0
            elif key==ord('v'):
                self.scan_view='status';self.offset=0;self.horizontal=0
            elif key==ord('i'):
                self.scan_view='collisions';self.show(self.live.collisions())
            elif self.scan_view=='list':
                keys,index=self.scanner_selection()
                if key in (ord('f'),ord('x'),curses.KEY_UP,curses.KEY_DOWN) and keys:
                    delta=-1 if key in (ord('f'),curses.KEY_UP) else 1
                    self.scan_cursor=(index+delta)%len(keys)
                    self.scan_key=keys[self.scan_cursor]
                elif key in (10,13,ord('c'),curses.KEY_RIGHT) and keys:
                    self.scan_view='details';self.offset=0;self.horizontal=0
                elif key in (ord('z'),curses.KEY_LEFT):self.menu=True
            elif key in (ord('f'),ord('x'),curses.KEY_UP,curses.KEY_DOWN,curses.KEY_PPAGE,curses.KEY_NPAGE):
                delta=-1 if key in (ord('f'),curses.KEY_UP,curses.KEY_PPAGE) else 1
                self.offset=max(0,self.offset+delta*(5 if key in (curses.KEY_PPAGE,curses.KEY_NPAGE) else 1))
            elif key in (ord('z'),ord('c'),curses.KEY_LEFT,curses.KEY_RIGHT):
                self.horizontal=max(0,min(4096,self.horizontal+(-4 if key in (ord('z'),curses.KEY_LEFT) else 4)))
        elif module == 'SIMULATOR':
            if self.sim_count_selection is not None:
                if key==27:
                    self.sim_count_selection=None
                    self.busy=self.sim_count_was_running
                    self.last_step=time.monotonic()
                elif key in (ord('f'),ord('z'),curses.KEY_UP,curses.KEY_LEFT):
                    self.sim_count_selection=(self.sim_count_selection-1)%len(SIMULATOR_COUNTS)
                elif key in (ord('x'),ord('c'),curses.KEY_DOWN,curses.KEY_RIGHT):
                    self.sim_count_selection=(self.sim_count_selection+1)%len(SIMULATOR_COUNTS)
                elif key in (10,13):
                    self.set_simulator_count(SIMULATOR_COUNTS[self.sim_count_selection])
                    self.sim_count_selection=None
                return
            if key in (10,13):
                if self.engine.tick >= self.engine.scenario.get('steps',30):
                    self.engine = Engine(self.engine.snapshot())
                    self.sim_packets = 0
                self.busy = not self.busy
                self.last_step = -float('inf')
                self.notice = ''
            elif key == ord('?'):
                self.sim_help = not self.sim_help
                self.offset = 0
                self.horizontal = 0
            elif key == ord('m') or key in map(ord,'1234'):
                modes = ['static','random','waypoint','manual']
                mode = modes[int(chr(key))-1] if key != ord('m') else modes[(modes.index(self.engine.state[0].get('mode','static'))+1)%4]
                self.set_simulator_mode(mode)
            elif key == ord('n'):
                current=len(self.engine.state)
                self.sim_count_selection=SIMULATOR_COUNTS.index(current) if current in SIMULATOR_COUNTS else 0
                self.sim_count_was_running=self.busy
                self.busy=False
                self.sim_help=False
                self.offset=0
                self.horizontal=0
                self.notice=''
            elif key in map(ord,'+-[]'):
                field = 'height' if chr(key) in '+-' else 'speed'
                for d in self.engine.state:
                    d[field] = max(0,min(250 if field=='speed' else 30000,d.get(field,5)+(1 if chr(key) in '+]' else -1)))
            elif key == ord('l'):
                path = await self.prompt('Scenario JSON')
                if path:
                    self.engine = Engine(load_scenario(path))
                    self.busy = False
                    self.sim_packets = 0
                    self.report = []
            elif key == ord('s'):
                path = await self.prompt('Save JSON path')
                if path:
                    save_scenario(self.engine.snapshot(),path)
                    self.notice = 'Saved '+path
            elif key == ord('p'):
                path = state_dir()/'simulation-preview.pcap'
                with Writer(path) as writer:
                    for event in self.engine.preview():writer.event(event)
                self.notice = 'Saved '+str(path)
            elif key == ord('r'):
                self.report = ['Raw local packets:']+[e.transport+' '+e.payload.hex() for e in self.engine.preview()]
                self.offset = 0
        elif module == 'SECURITY LAB':
            if key == ord('u'): self.show(await asyncio.to_thread(fuzz, 10000))
            elif key == ord('b'): self.show(await asyncio.to_thread(benchmark, 10000))
            elif key == ord('k'): self.show(await asyncio.to_thread(cpbs_session_test))
            elif key == ord('i'):
                value = await self.prompt('RID hex')
                if value: self.show(inspect(bytes.fromhex(value)))
            elif key == ord('d'):
                from simulator.engine import DEFAULT
                scenario = json.loads(json.dumps(DEFAULT))
                scenario['drones'] *= 2
                lab = Tracker(self.store, self.cfg, 'synthetic-collision')
                try:
                    for event in Engine(scenario).step(): lab.accept(event)
                    self.show(lab.collisions())
                finally: lab.close()
            elif key == ord('t'):
                path = await self.prompt('PCAP path')
                if path:
                    from security_lab.analysis import telemetry_anomalies
                    self.show(telemetry_anomalies(events(path)))
        elif module == 'PCAP TOOLS':
            if key == ord('o'):
                path = await self.prompt('PCAP path')
                if path: self.pcpath = path
            elif key in (10, 13) and self.pcpath:
                self.show(replay(self.store, self.cfg, self.pcpath))
            elif key in map(ord, 'jvt') and self.pcpath:
                path = await self.prompt('Export path')
                if path:
                    if key == ord('t'):
                        from decoder.astm import decode, DecodeError
                        with Writer(path) as writer:
                            for event in events(self.pcpath):
                                try: decode(event.payload)
                                except DecodeError: continue
                                writer.event(event)
                    else:
                        from decoder.astm import decode
                        export((dict(e.as_dict(), messages=json.dumps(decode(e.payload))) for e in events(self.pcpath)), path, 'csv' if key == ord('v') else 'json')
                    self.notice = 'Saved ' + path
            elif key == ord('p'):
                interface = await self.prompt('Monitor interface')
                if interface:
                    path = state_dir() / ('capture-' + str(int(time.time())) + '.pcap')
                    self.show({'captured': await capture(interface, path, 10), 'path': str(path)})
        elif module == 'DRONE DATABASE':
            if key in (10, 13):
                value = await self.prompt('Serial or MAC')
                if value is not None:
                    found = self.store.lookup(value, value)
                    self.match_lines = json.dumps(found, indent=2).splitlines() or ['No match']
            elif key in map(ord, 'ua'):
                path = await self.prompt('Import JSON' if key == ord('u') else 'FAA SQLite path')
                if path: self.show(self.store.import_faa(path) if key == ord('a') else self.store.import_rules(json.loads(Path(path).read_text())))
            elif key == ord('g'):
                from database.update import update_faa
                self.notice = 'Downloading FAA snapshot...'
                self.render()
                # Store connection stays on its owning thread; update is an explicit action.
                self.show(update_faa(self.store))
            elif key == ord('b'): self.show({'backup': str(self.store.backup())})
            elif key == ord('r'): self.show(self.store.stats())
        elif module == 'HISTORY':
            if key == ord('t'):
                for field in ('manufacturer', 'model', 'transport'):
                    value = await self.prompt(field + ' (empty=all)')
                    if value is None: return
                    if value: self.history_filters[field] = value
                    else: self.history_filters.pop(field, None)
            if key in map(ord, 'rt'):
                self.report = [f"{r['id']} {r['identifier']} {r['transport']} {r['manufacturer']} {r['model']}" for r in self.store.events(**self.history_filters, limit=500)]
            elif key in map(ord, 'jv'):
                path = await self.prompt('Export path')
                if path: export(self.store.events(**self.history_filters), path, 'csv' if key == ord('v') else 'json'); self.notice = 'Saved ' + path
            elif key == ord('p'): self.show({'pruned': self.store.prune(self.cfg['retention_days'])})
            elif key == ord('d'):
                if self.scanning: raise ValueError('Stop live scan before deleting history')
                if await self.prompt('Type DELETE to erase history') == 'DELETE':
                    self.live.close()
                    self.store.delete_history()
                    self.live = Tracker(self.store, self.cfg, 'live-tui')
                    self.scanner = Scanner(self.live, self.cfg)
                    self.show({'history_deleted': True})
        elif module == 'SETTINGS':
            if key in (10, 13):
                name = await self.prompt('Setting name')
                if name:
                    if name not in self.cfg: raise ValueError('Unknown setting')
                    value = await self.prompt('JSON value')
                    if value is not None:
                        candidate = dict(self.cfg, **{name: json.loads(value)})
                        validate(candidate); self.cfg.update(candidate); save(self.cfg)
                        self.notice = 'Saved; restart scanner to apply'
            elif key == ord('r'): self.show(await asyncio.to_thread(diagnose))
            elif key == ord('d'): self.cfg.update(DEFAULTS); save(self.cfg); self.notice = 'Defaults restored'
            elif key == ord('v'): self.show({'name': 'ROOT.RID', 'version': '1.0.2', 'author': 'root.edc'})

    async def loop(self):
        self.screen.nodelay(True)
        self.screen.keypad(True)
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        if curses.has_colors():
            curses.start_color()
            curses.init_pair(1, curses.COLOR_GREEN, curses.COLOR_BLACK)
            self.screen.bkgd(' ', curses.color_pair(1))
        try:
            while self.running:
                if self.scanning:self.live.expire()
                self.advance_simulator()
                self.render()
                key = self.screen.getch()
                if key == -1:
                    await asyncio.sleep(self.cfg['refresh_seconds']); continue
                if key in (ord('q'), ord('Q')): self.running = False
                elif not self.menu and self.selected==0:
                    try:
                        await self.action(key)
                    except Exception as exc:
                        self.notice=clean(f'{type(exc).__name__}: {exc}')
                elif not self.menu and self.selected==1 and self.sim_count_selection is not None:
                    await self.action(key)
                elif key == 27:
                    self.menu = True; self.offset = 0; self.horizontal = 0; self.report = []; self.busy = False
                elif self.menu:
                    if key in (curses.KEY_UP, curses.KEY_LEFT, ord('f'), ord('z'), ord('w'), ord('a')): self.selected = (self.selected - 1) % 8
                    elif key in (curses.KEY_DOWN, curses.KEY_RIGHT, ord('x'), ord('c'), ord('s'), ord('d')): self.selected = (self.selected + 1) % 8
                    elif ord('1') <= key <= ord('8'): self.selected = key - ord('1'); self.menu = False
                    elif key in (10, 13): self.menu = False
                    if not self.menu and self.selected == 7: self.running = False
                elif self.selected == 1 and not self.sim_help and self.engine and any(d.get('mode')=='manual' for d in self.engine.state) and key in map(ord, 'fxzc'):
                    if not self.engine:self.engine = Engine()
                    self.engine.manual({'f':'w','x':'s','z':'a','c':'d'}[chr(key)])
                elif key in (ord('f'),ord('x')):
                    self.offset=max(0,self.offset+(-1 if key==ord('f') else 1))
                elif key in (ord('z'),ord('c'),curses.KEY_LEFT,curses.KEY_RIGHT):
                    self.horizontal=max(0,min(4096,self.horizontal+(-4 if key in (ord('z'),curses.KEY_LEFT) else 4)))
                elif key in (curses.KEY_UP, curses.KEY_DOWN, curses.KEY_PPAGE, curses.KEY_NPAGE):
                    self.offset = max(0, self.offset + (-1 if key in (curses.KEY_UP, curses.KEY_PPAGE) else 1) * (5 if key in (curses.KEY_PPAGE, curses.KEY_NPAGE) else 1))
                else:
                    try:
                        await self.action(key)
                    except Exception as exc:
                        self.notice = clean(f'{type(exc).__name__}: {exc}')
                await asyncio.sleep(.02)
        finally:
            if self.scanning: await self.scanner.close()
            else: self.live.close()
            if self.lab: self.lab.close()

def run(store, cfg):
    curses.wrapper(lambda screen: asyncio.run(App(screen, store, cfg).loop()))
