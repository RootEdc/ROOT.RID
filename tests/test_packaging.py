import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from install import install,uninstall
from build_deb import archive
import tarfile,io

class PackagingTests(unittest.TestCase):
    def test_stage_install_update_uninstall_preserves_other_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);unrelated=root/'usr/share/APPLaunch/applications/existing.desktop'
            unrelated.parent.mkdir(parents=True);unrelated.write_text('existing app')
            manifest=install(tmp,launcher=True)
            self.assertTrue((root/'usr/bin/root-rid').exists())
            self.assertTrue((root/'usr/share/APPLaunch/applications/root-rid.desktop').exists())
            self.assertGreater(len(json.loads(manifest.read_text())['files']),40)
            install(tmp,launcher=True)
            uninstall(tmp)
            self.assertEqual(unrelated.read_text(),'existing app')
            self.assertFalse((root/'usr/bin/root-rid').exists())
            self.assertFalse(manifest.exists())
    def test_deb_contains_parent_directories(self):
        raw=archive([('./usr/lib/root-rid/main.py',b'pass',0o644)])
        with tarfile.open(fileobj=io.BytesIO(raw),mode='r:gz') as f:
            members=f.getmembers()
            self.assertEqual([m.name for m in members],['./usr','./usr/lib','./usr/lib/root-rid','./usr/lib/root-rid/main.py'])
            self.assertTrue(all(m.isdir() for m in members[:-1]))
    def test_unrelated_install_directory_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=Path(tmp)/'usr/lib/root-rid';app.mkdir(parents=True);(app/'mine').write_text('keep')
            with self.assertRaises(ValueError):install(tmp)
            self.assertEqual((app/'mine').read_text(),'keep')
