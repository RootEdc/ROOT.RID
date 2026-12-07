"""Tiny-screen result readability, stable selection and honest candidate labels."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from core.config import DEFAULTS
from database.store import Store
from simulator.engine import Engine,DEFAULT
from ui.tui import App
from ui.scanner_view import card,model_label,details

class Screen:
    def getmaxyx(self):return 10,40
    def erase(self):self.rows=[' '*40 for _ in range(10)]
    def addnstr(self,y,x,text,n,attr):
        value=str(text)[:n];row=self.rows[y];self.rows[y]=row[:x]+value+row[x+len(value):]
    def refresh(self):pass

class ScannerUiTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.store=Store(Path(self.tmp.name)/'test.db')
        self.screen=Screen();self.app=App(self.screen,self.store,DEFAULTS)
        self.app.menu=False;self.app.selected=0
        scenario=dict(DEFAULT,drones=[dict(DEFAULT['drones'][0],id=f'LABDRONE{i:012d}',transports=['wifi-beacon']) for i in range(5)])
        for event in Engine(scenario).step():self.app.live.accept(event)
        for track in self.app.live.tracks.values():
            track['matches']=[dict(kind='exact',manufacturer='LabMaker',model='Alpha',source='Synthetic fixture',confidence='low',updated='2026-12-07')]
    def tearDown(self):
        self.app.live.close();self.store.close();self.tmp.cleanup()
    async def test_first_two_results_are_visible_before_diagnostics(self):
        self.app.render();rows=self.screen.rows
        self.assertIn('5 signals',rows[1]);self.assertIn('LAB DATA',rows[1])
        self.assertIn('LABDRONE000000000000',rows[2]);self.assertIn('-45dBm',rows[2])
        self.assertIn('LabMaker / Alpha',rows[3])
        self.assertIn('LABDRONE000000000001',rows[4]);self.assertIn('LabMaker / Alpha',rows[5])
        self.assertIn('1-2/5',rows[6]);self.assertNotIn('Frames W:','\n'.join(rows[:7]))
    async def test_selection_paging_and_details_keep_full_identifier(self):
        self.app.render();await self.app.action(ord('x'));await self.app.action(ord('x'))
        self.app.render();self.assertIn('3-4/5',self.screen.rows[6])
        selected=self.app.scan_key;expected=self.app.live.tracks[selected]['identifier']
        await self.app.action(13);self.assertEqual(self.app.scan_view,'details')
        self.assertIn('ID: '+expected,self.app.lines())
        self.assertIn('Authentication: unverified',self.app.lines())
        await self.app.action(27);self.assertFalse(self.app.menu);self.assertEqual(self.app.scan_key,selected)
    async def test_new_packet_lru_order_does_not_move_selection(self):
        self.app.render();await self.app.action(ord('x'));key=self.app.scan_key
        self.app.live.tracks.move_to_end(key);self.app.render()
        self.assertEqual(self.app.scan_key,key);self.assertEqual(self.app.scan_cursor,1)
    async def test_expired_detail_never_switches_to_a_different_signal(self):
        self.app.render();await self.app.action(ord('c'))
        del self.app.live.tracks[self.app.scan_key]
        self.assertEqual(self.app.lines()[0],'Signal no longer active')
        await self.app.action(27);self.app.render();self.assertEqual(self.app.scan_view,'list')
    async def test_stop_keeps_results_and_restart_starts_fresh(self):
        self.app.scanning=True
        await self.app.action(ord('s'))
        self.assertFalse(self.app.scanning);self.assertEqual(len(self.app.live.tracks),5)
        self.app.render();self.assertIn('STOPPED 5',self.screen.rows[1])
        with patch('scanner.combined.Scanner.start',new=AsyncMock()):await self.app.action(ord('s'))
        self.assertTrue(self.app.scanning);self.assertEqual(len(self.app.live.tracks),0)
    async def test_empty_status_explains_adb_without_hiding_results(self):
        self.app.live.tracks.clear();self.app.scanner.status['wifi']='ADB mode: USB-SW right for Wi-Fi'
        self.app.scanner.status['ble']='hci0 passive HCI RX legacy';self.app.scanner.status['ble_reports']=66
        self.app.render();text='\n'.join(self.screen.rows)
        self.assertIn('USB-SW -> right',text);self.assertIn('B:66',text);self.assertIn('No Remote ID received yet',text)
        await self.app.action(ord('v'));self.assertEqual(self.app.scan_view,'status')
        await self.app.action(27);self.assertEqual(self.app.scan_view,'list')
    async def test_oui_does_not_create_false_model_ambiguity(self):
        track=next(iter(self.app.live.tracks.values()))
        track['matches'].append(dict(kind='oui',manufacturer='OtherRadioVendor',model='',source='Fixture OUI',confidence='low'))
        self.assertEqual(model_label(track),'LabMaker / Alpha')
        self.assertTrue(any('OtherRadioVendor' in line for line in details(track)))
        track['matches'].append(dict(kind='range',manufacturer='LabMaker',model='Beta',source='Fixture range',confidence='low'))
        self.assertEqual(model_label(track),'Ambiguous: 2 models')
    async def test_small_cards_preserve_signal_and_unknowns(self):
        track=next(iter(self.app.live.tracks.values()));track['identifier']='0123456789ABCDEF'*3
        for width in (19,39):
            lines=card(track,width,True,track['seen_monotonic']+7)
            self.assertTrue(all(len(line)<=width for line in lines));self.assertIn('-45dBm',lines[0]);self.assertTrue(lines[1].endswith('7s'))
        track['matches']=[];self.assertEqual(model_label(track),'Model unknown')
