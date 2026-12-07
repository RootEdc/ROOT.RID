import asyncio
import io
import json
import os
import random
import sqlite3
import struct
import tempfile
import unittest
from pathlib import Path
from core.config import DEFAULTS, validate
from core.events import Reception
from core.tracker import Tracker
from database.store import Store, export
from decoder.astm import decode, DecodeError
from scanner.wifi import parse_frame, radiotap
from scanner.ble import service_event
from scanner.nan import SERVICE_ID, extract
from scanner.combined import Scanner
from simulator.engine import Engine, DEFAULT, basic, location, pack, validate as validate_scenario
from security_lab.analysis import fuzz, inspect, cpbs_heartbeat_inspect, telemetry_anomalies, validate_serial
from pcap.tools import Writer, events, read_packets, CaptureError, LAB_MAGIC, hci_events
from ui.tui import clean, page_lines, put, App


def beacon(payload):
    info = b'\xfa\x0b\xbc\x0d\x01' + payload
    return b'\x80\0\0\0' + b'\xff'*6 + bytes.fromhex('001122334455')*2 + b'\0\0' + b'\0'*12 + bytes([221, len(info)]) + info

class DecoderTests(unittest.TestCase):
    def test_basic_and_binary_id(self):
        d = decode(basic('TEST123'))[0]
        self.assertEqual(d['identifier'], 'TEST123')
        self.assertEqual(d['authentication'], 'unverified')
        raw = bytes([2, 0x42]) + bytes(range(20)) + b'\0'*3
        self.assertEqual(decode(raw)[0]['identifier'], bytes(range(20)).hex())
    def test_location_known_wire(self):
        # Fixed independent wire fixture: south/west coords, high-speed multiplier.
        data = bytes.fromhex('12230a0a0400149fde80729bc2b80bf00ab00b0000c8010000')
        d = decode(data)[0]
        self.assertEqual(d['latitude'], -56)
        self.assertEqual(d['longitude'], -103)
        self.assertEqual(d['speed'], 71.25)
        self.assertEqual(d['heading'], 190)
        self.assertEqual(d['height'], 496)
    def test_roundtrip_high_speed_and_sentinels(self):
        d = decode(location(52, 21, 50, 200, 270, 11))[0]
        self.assertAlmostEqual(d['speed'], 200.25)
        self.assertEqual(d['heading'], 270)
        self.assertIsNone(d['altitude_geo'])
        self.assertIsNone(d['vertical_speed'])
    def test_all_types(self):
        for kind in (0, 1, 2, 3, 4, 5):
            b = bytearray(25); b[0] = (kind << 4) | 2
            self.assertEqual(decode(bytes(b))[0]['type_code'], kind)
    def test_auth_length_and_presence(self):
        b = bytearray(25); b[:4] = bytes([0x22, 0x50, 1, 40])
        self.assertEqual(decode(bytes(b))[0]['authentication'], 'present-unverified')
        b[3] = 41
        with self.assertRaises(DecodeError): decode(bytes(b))
    def test_pack_and_malformed(self):
        self.assertEqual(len(decode(pack([basic('A'), basic('B')]))), 2)
        bad = [b'', b'\xf2\x00\xff', b'\xf2\x19\x09', basic('A')[:-1], bytes([0x62])+b'\0'*24,
               bytes([0xf2,25,1])+bytes([0xf2])+b'\0'*24, bytes([3])+b'\0'*24]
        for raw in bad:
            with self.subTest(raw=raw):
                with self.assertRaises(DecodeError): decode(raw)
    def test_no_crash_random_input(self):
        rng = random.Random(12)
        for _ in range(5000):
            raw = rng.randbytes(rng.randrange(300))
            try: decode(raw)
            except DecodeError: pass
    def test_fuzz(self):
        r = fuzz(2000)
        self.assertEqual(r.get('accepted', 0) + r.get('rejected', 0), 2000)
    def test_identity_is_format_only(self):
        self.assertTrue(validate_serial('ABCD3ABC')['valid_format'])
        self.assertFalse(validate_serial('ABCD3AB')['valid_format'])
        self.assertEqual(validate_serial('ABCD3ABC')['authenticity'], 'unverified')

class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)
        self.store = Store(self.path / 'test.db')
    def tearDown(self):
        self.store.close(); self.tmp.cleanup()
    def rules(self):
        return [dict(kind='exact', value='ABC0001', manufacturer='M', model='X', source='fixture'),
                dict(kind='range', value='ABC0000', end_value='ABC9999', manufacturer='M', model='Y', source='fixture'),
                dict(kind='prefix', value='ABC', manufacturer='N', model='Z', source='fixture'),
                dict(kind='oui', value='001122', manufacturer='RadioVendor', model='NotModel', source='fixture')]
    def test_rules_ambiguity_and_oui_scope(self):
        self.store.import_rules(self.rules())
        self.assertEqual(len(self.store.lookup('ABC0001')), 3)
        self.assertEqual(len(self.store.lookup('ABC01')), 1)
        matches = self.store.lookup(mac='00:11:22:33:44:55')
        self.assertEqual(matches[0]['model'], '')
        self.assertEqual(self.store.lookup(mac='02:11:22:33:44:55'), [])
    def test_backup_and_invalid_update(self):
        result = self.store.import_rules(self.rules())
        self.assertTrue(Path(result['backup']).exists())
        with self.assertRaises(ValueError):
            self.store.import_rules([dict(kind='range', value='ZZZ', end_value='AAA', manufacturer='bad', source='fixture')], 'fixture')
        self.assertEqual(self.store.stats()['rules'], 4)
    def test_dedup_ttl_and_bound(self):
        tracker = Tracker(self.store, {**DEFAULTS, 'max_tracks': 2, 'inactive_seconds': 5})
        event = Reception(basic('ABC0001'), 'a', 'ble-legacy', 100)
        tracker.accept(event, now=0)
        tracker.accept(event, now=1)
        self.assertEqual(tracker.stats['duplicates'], 1)
        self.assertEqual(self.store.stats()['events'], 1)
        self.assertEqual(len(tracker.tracks), 1)
        tracker.expire(now=7)
        self.assertEqual(len(tracker.tracks), 0)
        for i in range(20): tracker.accept(Reception(basic('X'), str(i), 'wifi-beacon'), now=8)
        self.assertEqual(len(tracker.tracks), 2)
        self.assertLessEqual(len(tracker.seen), 24)
        tracker.close()
    def test_collision_and_provenance(self):
        tracker = Tracker(self.store, DEFAULTS)
        for source in ('a', 'b'):
            tracker.accept(Reception(basic('ABC'), source, 'wifi-beacon', synthetic=True))
        self.assertEqual(len(tracker.collisions()), 1)
        row = next(self.store.events())
        self.assertTrue(json.loads(row['data'])['event']['synthetic'])
        tracker.close()
    def test_history_export_filter_and_retention(self):
        self.store.import_rules(self.rules())
        t = Tracker(self.store, DEFAULTS)
        t.accept(Reception(basic('ABC0001'), 'a', 'wifi-beacon', 1))
        t.close()
        self.assertEqual(len(list(self.store.events(manufacturer='M'))), 1)
        self.assertEqual(list(self.store.events(manufacturer='absent')), [])
        self.assertEqual(len(list(self.store.events(manufacturer='N',model='Z'))),1)
        self.assertEqual(list(self.store.events(manufacturer='M',model='Z')),[])
        for fmt in ('json','csv'):
            p = self.path / ('out.'+fmt); export(self.store.events(), p, fmt); self.assertTrue(p.stat().st_size)
        self.assertEqual(self.store.prune(1), 1)
        self.store.delete_history(); self.assertEqual(self.store.stats()['sessions'], 0)
    def test_nonserial_does_not_match_serial_database(self):
        self.store.import_rules(self.rules())
        msg = bytearray(basic('ABC0001')); msg[1] = 0x22
        t = Tracker(self.store, DEFAULTS); t.accept(Reception(bytes(msg),'a','ble-legacy'))
        self.assertEqual(next(iter(t.tracks.values()))['matches'], []); t.close()
    def test_bounded_queue(self):
        t = Tracker(self.store, DEFAULTS); scanner = Scanner(t, {**DEFAULTS,'queue_size':2})
        for _ in range(5): scanner.emit(Reception(basic('X'), 'a', 'ble-legacy'))
        self.assertEqual(scanner.queue.qsize(), 2); self.assertEqual(scanner.status['dropped'], 3); t.close()

class TransportTests(unittest.TestCase):
    def test_wifi_beacon(self):
        event = parse_frame(beacon(pack([basic('X')])), 105)[0]
        self.assertEqual(decode(event.payload)[0]['identifier'], 'X')
        self.assertEqual(event.source, '00:11:22:33:44:55')
    def test_radiotap_alignment_and_flags(self):
        rt = struct.pack('<BBHI', 0,0,15,0x2a) + bytes([0,0]) + struct.pack('<HHb',2412,0,-53)
        event = parse_frame(rt + beacon(basic('X')))[0]
        self.assertEqual((event.rssi,event.channel), (-53,1))
        malformed = bytearray(rt); malformed[2] = 8
        with self.assertRaises(ValueError): parse_frame(bytes(malformed) + beacon(basic('X')))
    def test_nan_optional_fields(self):
        payload = pack([basic('NAN')])
        sda = SERVICE_ID + bytes([1,0,0x5c]) + b'\x00\x00' + b'\x02AB' + b'\x01C' + bytes([1+len(payload), 3]) + payload
        body = b'\x04\x09\x50\x6f\x9a\x13' + bytes([3]) + struct.pack('<H',len(sda)) + sda
        self.assertEqual(extract(body), payload)
        self.assertIsNone(extract(body[:-1]))
    def test_ble(self):
        event = service_event(b'\x0d\x07' + basic('B'), 'mac', -50)
        self.assertEqual(event.transport, 'ble-unknown-phy')
        self.assertEqual(service_event(b'\x0d\0'+pack([basic('X')]), 'm').transport, 'ble-extended')
        with self.assertRaises(ValueError): service_event(b'\0', 'm')
    def test_hci_legacy(self):
        ad = bytes([30,0x16,0xfa,0xff,0x0d,1]) + basic('B')
        report = bytes([0,0]) + bytes.fromhex('554433221100') + bytes([len(ad)]) + ad + struct.pack('b',-60)
        body = bytes([2,1]) + report
        event = list(hci_events(bytes([4,0x3e,len(body)])+body,100,187))[0]
        self.assertEqual(event.rssi,-60);self.assertEqual(event.transport,'ble-legacy')
    def test_transport_random_fuzz(self):
        rng = random.Random(11)
        for _ in range(3000):
            raw = rng.randbytes(rng.randrange(512))
            try: parse_frame(raw)
            except ValueError: pass
            extract(raw)

class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'sample.pcap'
    def tearDown(self): self.tmp.cleanup()
    def test_lab_pcap_roundtrip(self):
        generated = list(Engine().events())
        with Writer(self.path) as writer:
            for e in generated: writer.event(e)
        actual = list(events(self.path))
        self.assertEqual([e.as_dict() for e in generated], [e.as_dict() for e in actual])
        self.assertTrue(all(e.synthetic for e in actual))
    def test_raw_capture_filter(self):
        with Writer(self.path,105) as writer: writer.packet(100,beacon(basic('X')))
        self.assertEqual(len(list(events(self.path))),1)
    def test_truncation_and_oversize(self):
        with Writer(self.path) as writer: writer.event(Engine().step()[0])
        self.path.write_bytes(self.path.read_bytes()[:-1])
        with self.assertRaises(CaptureError): list(read_packets(self.path))
        self.path.write_bytes(b'\xd4\xc3\xb2\xa1'+struct.pack('<HHIIII',2,4,0,0,65535,127)+struct.pack('<IIII',1,0,0xffffffff,0xffffffff))
        with self.assertRaises(CaptureError): list(read_packets(self.path))
    def test_pcapng(self):
        def block(kind,body):
            size=len(body)+12
            return struct.pack('<II',kind,size)+body+struct.pack('<I',size)
        shb=block(0x0a0d0d0a,struct.pack('<IHHq',0x1a2b3c4d,1,0,-1))
        idb=block(1,struct.pack('<HHI',105,0,65535))
        frame=beacon(basic('N'))
        epb=block(6,struct.pack('<IIIII',0,0,1000000,len(frame),len(frame))+frame+b'\0'*((-len(frame))%4))
        self.path.write_bytes(shb+idb+epb)
        self.assertEqual(list(events(self.path))[0].timestamp,1)

class SimulationUiTests(unittest.TestCase):
    def test_determinism_and_modes(self):
        self.assertEqual([e.as_dict() for e in Engine().events()],[e.as_dict() for e in Engine().events()])
        for mode in ('static','manual','random','waypoint'):
            s=json.loads(json.dumps(DEFAULT));s['drones'][0].update(mode=mode,waypoints=[[52,21],[52.001,21.001]])
            engine=Engine(s);engine.manual('d')
            self.assertTrue(all(e.synthetic for e in engine.step()))
            for e in engine.step(): decode(e.payload)
    def test_invalid_scenario(self):
        for s in ({'drones':[]},{**DEFAULT,'steps':-1},{**DEFAULT,'interval':float('nan')}):
            with self.assertRaises(ValueError): validate_scenario(s)
    def test_sanitized_small_screen(self):
        self.assertEqual(clean('a\x1b[31m\n'), 'a?[31m?')
        self.assertEqual(page_lines(['a','b','c'],1,100),(['c'],2))
        class Tiny:
            def getmaxyx(self): return 2,2
            def addnstr(self,y,x,text,n,attr): self.text=text[:n]
        s=Tiny();put(s,0,0,'hello');self.assertEqual(s.text,'h')
    def test_telemetry_jump(self):
        a=Reception(location(52,21,30,1,0,0),'x','wifi-beacon',100)
        b=Reception(location(53,21,30,1,0,1),'x','wifi-beacon',101)
        self.assertEqual(telemetry_anomalies([a,b])[0]['issue'],'claimed position jump')
    def test_cpbs_optional(self):
        try: import nacl
        except ImportError: self.skipTest('PyNaCl not installed')
        from security_lab.analysis import cpbs_session_test
        r=cpbs_session_test()
        self.assertTrue(all(r[k] for k in ('heartbeat_signature_valid','wrong_key_rejected','tamper_rejected','data_signature_valid','session_id_bound')))
        self.assertFalse(r['identity_authenticated'])

if __name__ == '__main__': unittest.main()

class HciPassiveTests(unittest.TestCase):
    def test_only_passive_scan_parameters(self):
        from scanner.hci import scan_parameters
        op,p=scan_parameters(False)
        self.assertEqual(op,0x200b);self.assertEqual(p[0],0)
        for coded in (False,True):
            op,p=scan_parameters(True,coded)
            self.assertEqual(op,0x2041);self.assertEqual(p[2],5 if coded else 1)
            self.assertEqual(p[3],0)
            if coded:self.assertEqual(p[8],0)
    def test_hci_extended_report(self):
        ad=bytes([30,0x16,0xfa,0xff,0x0d,1])+basic('EXT')
        hdr=struct.pack('<HB6sBBBbbHB6sB',0,0,bytes.fromhex('554433221100'),1,0,0,0,-55,0,0,b'\0'*6,len(ad))
        body=bytes([13,1])+hdr+ad
        e=list(hci_events(bytes([4,0x3e,len(body)])+body,100,187))[0]
        self.assertEqual(e.transport,'ble-extended');self.assertEqual(e.rssi,-55)

class MonitorSafetyTests(unittest.TestCase):
    def test_connected_usb_is_never_reconfigured(self):
        from hardware.wifi import MonitorLease
        from unittest.mock import patch
        lease=MonitorLease('wlan1')
        commands=[]
        def checked(command):
            commands.append(command)
            return json.dumps([{'flags':['UP'],'addr_info':[{'scope':'global','local':'192.0.2.2'}]}])
        with patch('hardware.wifi.monitor_interfaces',return_value=[]), patch.object(lease,'candidates',return_value=['wlan1']),patch.object(lease,'checked',side_effect=checked):
            with self.assertRaises(RuntimeError):lease.__enter__()
        self.assertEqual(len(commands),1)
        self.assertEqual(commands[0][0:3],['ip','-json','address'])
    def test_wlan0_selection_is_refused(self):
        from hardware.wifi import MonitorLease
        from unittest.mock import patch
        lease=MonitorLease('wlan0')
        with patch('hardware.wifi.monitor_interfaces',return_value=[]),patch.object(lease,'candidates',return_value=['wlan1']):
            with self.assertRaises(RuntimeError):lease.__enter__()
    def test_partial_setup_restores_original_usb_state(self):
        from hardware.wifi import MonitorLease
        from unittest.mock import patch
        lease=MonitorLease('wlan1');calls=[]
        def checked(command):
            calls.append(command)
            if command[:3]==['ip','-json','address']:return json.dumps([{'flags':['UP'],'addr_info':[]}])
            if command[-1]=='link':return 'Not connected.\n'
            if command[:2]==['iw','dev'] and command[-1]=='info':return 'wiphy 1\n'
            if command[:2]==['iw','phy'] and command[-1]=='info':return '* monitor\n'
            if command[:3]==['ip','link','set'] and command[-1]=='up':raise RuntimeError('simulated USB disappearance')
            return ''
        def run(command):calls.append(command);return {'code':0,'stdout':'yes\n'}
        with patch('hardware.wifi.monitor_interfaces',return_value=[]),patch.object(lease,'candidates',return_value=['wlan1']),patch.object(lease,'checked',side_effect=checked),patch('hardware.wifi.run',side_effect=run),patch('hardware.wifi.Path.exists',autospec=True,side_effect=lambda p: str(p)!='/sys/class/net/rridmon' or lease.created=='rridmon'):
            with self.assertRaises(RuntimeError):lease.__enter__()
        self.assertIn(['iw','dev','rridmon','del'],calls)
        self.assertIn(['ip','link','set','wlan1','up'],calls)
        self.assertIn(['nmcli','device','set','wlan1','managed','yes'],calls)
        self.assertFalse(any('wlan0' in c for c in calls))

class EnvelopeValidationTests(unittest.TestCase):
    def test_bad_metadata_is_rejected(self):
        for changes in ({'source':'x'*65},{'timestamp':float('nan')},{'synthetic':'false'},{'transport':'unknown'},{'rssi':500},{'channel':0}):
            args=dict(payload=basic('A'),source='a',transport='ble-legacy');args.update(changes)
            with self.assertRaises(ValueError):Reception(**args)
    def test_bad_scenario_types_are_rejected(self):
        import copy
        for change in ({'drones':[None]},{'seed':{}},{'drones':[dict(DEFAULT['drones'][0],id='żółw')]},{'drones':[dict(DEFAULT['drones'][0],waypoints=[None])]}):
            s=copy.deepcopy(DEFAULT);s.update(change)
            with self.assertRaises(ValueError):validate_scenario(s)

class ScannerLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_usb_arrival_after_scan_start_is_detected(self):
        from unittest.mock import patch
        entered=[];closed=[]
        class Lease:
            disconnected=False;errors=[]
            def __init__(self,*args):self.number=len(entered)
            def __enter__(self):entered.append(self.number);return None if len(entered)==1 else 'rridmon'
            def __exit__(self,*args):closed.append(self.number)
        with tempfile.TemporaryDirectory() as tmp:
            store=Store(Path(tmp)/'lifecycle.db');tracker=Tracker(store,DEFAULTS);scanner=Scanner(tracker,DEFAULTS)
            async def receive(interface,emit,status,stop):
                self.assertEqual(interface,'rridmon');status['wifi']='RX';stop.set()
            try:
                with patch('hardware.wifi.MonitorLease',Lease),patch('scanner.combined.wifi.receive',side_effect=receive):
                    await asyncio.wait_for(scanner.run_wifi(),3)
                self.assertEqual(len(entered),2);self.assertEqual(len(closed),2)
            finally:tracker.close();store.close()
    async def test_stop_during_monitor_setup_waits_then_cleans(self):
        import threading
        from unittest.mock import patch
        started=threading.Event();release=threading.Event();sequence=[]
        class Lease:
            disconnected=False;errors=[]
            def __init__(self,*args):pass
            def __enter__(self):
                started.set();release.wait(2);sequence.append('setup-finished');return 'rridmon'
            def __exit__(self,*args):sequence.append('cleanup')
        with tempfile.TemporaryDirectory() as tmp:
            store=Store(Path(tmp)/'cancel.db');tracker=Tracker(store,DEFAULTS);scanner=Scanner(tracker,DEFAULTS)
            try:
                with patch('hardware.wifi.MonitorLease',Lease):
                    task=asyncio.create_task(scanner.run_wifi())
                    while not started.is_set():await asyncio.sleep(.01)
                    task.cancel();asyncio.get_running_loop().call_later(.05,release.set)
                    await asyncio.gather(task,return_exceptions=True)
                self.assertEqual(sequence,['setup-finished','cleanup'])
            finally:release.set();tracker.close();store.close()

class SentinelBoundaryTests(unittest.TestCase):
    def test_wire_unknowns_are_not_real_telemetry(self):
        data=bytearray(25);data[0:5]=bytes([0x12,3,181,255,126]);data[21:23]=b'\xff\xff'
        d=decode(bytes(data))[0]
        for field in ('heading','speed','vertical_speed','height','timestamp'):self.assertIsNone(d[field])
    def test_low_multiplier_255_is_valid_6375_speed(self):
        data=bytearray(location(52,21,30,63.75,0,0));data[1]&=~1;data[3]=255
        self.assertEqual(decode(bytes(data))[0]['speed'],63.75)
        self.assertEqual(decode(location(52,21,30,63.75,0,0))[0]['speed'],63.75)
    def test_vertical_315_is_real_speed(self):
        data=bytearray(location(52,21,30,5,0,0));data[4]=63
        self.assertEqual(decode(bytes(data))[0]['vertical_speed'],31.5)
