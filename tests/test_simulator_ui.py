"""Exercise simulator actions and the actual tiny-screen rendering contract."""
import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from core.config import DEFAULTS
from database.store import Store
from decoder.astm import decode
from simulator.engine import Engine
from ui.tui import App

class Screen:
    def __init__(self):self.erase()
    def getmaxyx(self):return 10,40
    def erase(self):self.rows=[' '*40 for _ in range(10)]
    def addnstr(self,y,x,text,n,attr):
        value=str(text)[:n];row=self.rows[y];self.rows[y]=row[:x]+value+row[x+len(value):]
    def refresh(self):pass

class SimulatorUiTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)
        self.store=Store(self.path/'test.db');self.screen=Screen()
        self.app=App(self.screen,self.store,DEFAULTS)
        self.app.menu=False;self.app.selected=1
    def tearDown(self):
        self.app.live.close()
        if self.app.lab:self.app.lab.close()
        self.store.close();self.tmp.cleanup()
    async def test_real_small_screen_shows_status_position_height_before_help(self):
        await self.app.action(13);self.app.advance_simulator(now=0);self.app.render()
        self.assertIn('RUN RANDOM 1/30',self.screen.rows[1])
        self.assertIn('52.',self.screen.rows[2]);self.assertIn('21.',self.screen.rows[2])
        self.assertIn('H:30m V:5m/s',self.screen.rows[3])
    async def test_start_pause_and_requested_interval(self):
        self.app.engine.scenario['interval']=.1
        await self.app.action(13);self.app.advance_simulator(now=0)
        self.app.advance_simulator(now=.09);self.assertEqual(self.app.engine.tick,1)
        self.app.advance_simulator(now=.11);self.assertEqual(self.app.engine.tick,2)
        await self.app.action(13);self.app.advance_simulator(now=10)
        self.assertEqual(self.app.engine.tick,2)
        self.assertGreater(self.store.stats()['events'],0)
    async def test_tick_does_not_reset_scroll_or_raw_view(self):
        self.app.offset=3;self.app.horizontal=4
        await self.app.action(13);self.app.advance_simulator(now=0)
        self.assertEqual((self.app.offset,self.app.horizontal),(3,4))
    async def test_finite_scenario_finishes_and_can_restart(self):
        self.app.engine.scenario['steps']=2
        await self.app.action(13)
        self.app.advance_simulator(now=0);self.app.advance_simulator(now=1)
        self.assertEqual(self.app.engine.tick,2);self.assertFalse(self.app.busy)
        self.app.render();self.assertIn('DONE',self.screen.rows[1])
        await self.app.action(13);self.app.advance_simulator(now=2)
        self.assertEqual(self.app.engine.tick,1);self.assertTrue(self.app.busy)
    async def test_save_key_is_not_consumed_as_manual_south(self):
        await self.app.action(ord('4'))
        before=self.app.engine.state[0]['latitude'];path=self.path/'scenario.json'
        self.app.prompt=AsyncMock(return_value=str(path))
        await self.app.action(ord('s'))
        self.app.prompt.assert_awaited_once()
        self.assertEqual(json.loads(path.read_text())['drones'][0]['mode'],'manual')
        self.assertEqual(self.app.engine.state[0]['latitude'],before)
    async def test_preview_pcap_does_not_move_or_advance(self):
        before=json.dumps(self.app.engine.state);tick=self.app.engine.tick
        with patch('ui.tui.state_dir',return_value=self.path):await self.app.action(ord('p'))
        self.assertEqual(json.dumps(self.app.engine.state),before);self.assertEqual(self.app.engine.tick,tick)
        from pcap.tools import events
        actual=list(events(self.path/'simulation-preview.pcap'))
        self.assertTrue(actual);self.assertTrue(all(e.synthetic for e in actual))
        for event in actual:decode(event.payload)
    async def test_manual_mode_save_reload_multi_and_help(self):
        await self.app.action(ord('4'))
        before=dict(self.app.engine.state[0]);self.app.engine.manual('w')
        self.assertGreater(self.app.engine.state[0]['latitude'],before['latitude'])
        await self.app.action(ord('n'));await self.app.action(ord('x'));await self.app.action(13);self.assertEqual(len(self.app.engine.state),5)
        self.assertTrue(all(d['mode']=='manual' for d in self.app.engine.state))
        await self.app.action(ord('?'));self.assertTrue(self.app.sim_help)
        self.assertIn('Manual: F north X south',self.app.lines())
    async def test_simulator_error_stops_run_and_keeps_app_usable(self):
        await self.app.action(13)
        with patch.object(self.app.engine,'step',side_effect=ValueError('bad synthetic data')):
            self.app.advance_simulator(now=0)
        self.assertFalse(self.app.busy);self.assertIn('Simulator error',self.app.notice)
        self.app.render();self.assertIn('PAUSED',self.screen.rows[1])

class BluetoothLeaseTests(unittest.TestCase):
    def setUp(self):
        from scanner.power import RfkillLease
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.rf=self.root/'rfkill0';self.rf.mkdir()
        for key,value in [('type','bluetooth'),('name','hci0'),('soft','1'),('hard','0')]:
            (self.rf/key).write_text(value)
        self.calls=[];self.lease=RfkillLease('hci0',{})
    def tearDown(self):self.tmp.cleanup()
    def command(self,args):self.calls.append(args);return {'code':0,'stdout':''}
    def paths(self,value):
        if value=='/sys/class/rfkill':return self.root
        if value.startswith('/sys/class/rfkill/'):return self.root/Path(value).name
        return Path(value)
    def test_selected_bluetooth_only_unblocked_and_restored(self):
        with patch('scanner.power.Path',side_effect=self.paths),patch('scanner.power.run',side_effect=self.command):
            self.lease.acquire();self.lease.restore()
        self.assertEqual(self.calls,[['rfkill','unblock','0'],['rfkill','block','0']])
    def test_originally_unblocked_controller_is_left_unblocked(self):
        (self.rf/'soft').write_text('0')
        with patch('scanner.power.Path',side_effect=self.paths),patch('scanner.power.run',side_effect=self.command):
            self.lease.acquire();self.lease.restore()
        self.assertEqual(self.calls,[])
    def test_hardware_block_refused(self):
        (self.rf/'hard').write_text('1')
        with patch('scanner.power.Path',side_effect=self.paths),patch('scanner.power.run',side_effect=self.command):
            with self.assertRaises(RuntimeError):self.lease.acquire()
        self.assertEqual(self.calls,[])
    def test_reused_rfkill_index_never_blocks_wifi(self):
        with patch('scanner.power.Path',side_effect=self.paths),patch('scanner.power.run',side_effect=self.command):
            self.lease.acquire();(self.rf/'type').write_text('wlan');self.lease.restore()
        self.assertEqual(self.calls,[['rfkill','unblock','0']])
        self.assertIn('ble_restore_error',self.lease.status)

class BluetoothTransitionTests(unittest.IsolatedAsyncioTestCase):
    async def test_unblock_race_waits_for_in_progress_transition(self):
        from types import SimpleNamespace
        from scanner.power import BlueZError,set_power
        reads=0;sets=0
        async def call(member,signature,body):
            nonlocal reads,sets
            if member=='Get':
                reads+=1
                return SimpleNamespace(body=[SimpleNamespace(value=reads>1)])
            sets+=1;raise BlueZError('org.bluez.Error.InProgress',[''])
        with patch('scanner.power.asyncio.sleep',new=AsyncMock()):
            await set_power(call,'org.bluez.Adapter1',lambda t,v:v,True)
        self.assertEqual((reads,sets),(2,1))
    async def test_nontransient_permission_error_is_not_retried(self):
        from types import SimpleNamespace
        from scanner.power import BlueZError,set_power
        calls=[]
        async def call(member,signature,body):
            calls.append(member)
            if member=='Get':return SimpleNamespace(body=[SimpleNamespace(value=False)])
            raise BlueZError('org.bluez.Error.NotAuthorized',['denied'])
        with self.assertRaisesRegex(BlueZError,'NotAuthorized'):
            await set_power(call,'org.bluez.Adapter1',lambda t,v:v,True)
        self.assertEqual(calls,['Get','Set'])

class SimulatorCountTests(unittest.IsolatedAsyncioTestCase):
    setUp=SimulatorUiTests.setUp
    tearDown=SimulatorUiTests.tearDown
    async def test_presets_decode_and_save_exact_requested_drone_counts(self):
        from simulator.engine import load
        for count in (1,5,10,20):
            with self.subTest(count=count):
                self.app.set_simulator_count(count)
                self.assertEqual(len(self.app.engine.state),count)
                self.assertEqual(len({d['id'] for d in self.app.engine.state}),count)
                await self.app.action(13);self.app.advance_simulator(now=0)
                actual={m['identifier'] for e in self.app.sim_preview for m in decode(e.payload) if m['type_code']==0}
                self.assertEqual(len(actual),count)
                self.assertTrue(all(e.synthetic for e in self.app.sim_preview))
                path=self.path/f'{count}.json'
                self.app.prompt=AsyncMock(return_value=str(path));await self.app.action(ord('s'))
                self.assertEqual(len(load(path)['drones']),count)
    async def test_chooser_fits_screen_and_manual_keys_navigate_it(self):
        await self.app.action(ord('4'));await self.app.action(ord('n'));self.app.render()
        text='\n'.join(self.screen.rows)
        for count in (1,5,10,20):self.assertIn(str(count)+' drone',text)
        await self.app.action(ord('c'));self.assertEqual(self.app.sim_count_selection,1)
        await self.app.action(ord('x'));self.assertEqual(self.app.sim_count_selection,2)
        await self.app.action(ord('f'));self.assertEqual(self.app.sim_count_selection,1)
        await self.app.action(ord('z'));self.assertEqual(self.app.sim_count_selection,0)
        await self.app.action(ord('f'));self.assertEqual(self.app.sim_count_selection,3)
        await self.app.action(13);self.assertEqual(len(self.app.engine.state),20)
        self.assertIsNone(self.app.sim_count_selection);self.assertFalse(self.app.busy)
    async def test_cancel_keeps_original_scenario_and_running_state(self):
        await self.app.action(13);self.assertTrue(self.app.busy)
        before=self.app.engine
        await self.app.action(ord('n'));self.assertFalse(self.app.busy)
        await self.app.action(ord('x'));await self.app.action(27)
        self.assertIs(self.app.engine,before);self.assertEqual(len(self.app.engine.state),1)
        self.assertTrue(self.app.busy);self.assertIsNone(self.app.sim_count_selection)
