from pathlib import Path
import copy,json,os,stat,unittest
from unittest.mock import patch
import test_core
import core

class VariantTests(unittest.TestCase):
    def setUp(self):
        self.fixture=test_core.InstallerTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        for key in ("manifest","bundle","game","content","root"):setattr(self,key,getattr(self.fixture,key))
        base=copy.deepcopy(self.manifest);base['variants']={}
        for key,exe in [('windows','Game.exe'),('linux','Game.x86_64')]:
            variant=copy.deepcopy(self.manifest);variant['executable']=exe;variant['payload_dir']=key+'/payload'
            for name,data in self.content.items():
                p=self.bundle/key/'payload'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
            base['variants'][key]=variant
        self.manifest=base;self.save_manifest();self.engine=core.Installer(self.bundle,running=lambda _:False)
    def save_manifest(self):
        (self.bundle/"game.json").write_text(json.dumps(self.manifest))
    def snapshot(self):return self.fixture.snapshot()
    def test_native_selected_and_removed(self):
        (self.game/'Game.exe').rename(self.game/'Game.x86_64')
        with patch('core.sys.platform','linux'):
            self.engine.install(self.game)
            self.assertEqual(self.engine.game['variant'],'linux')
            self.engine.uninstall(self.game)
    def test_mixed_platforms_refused_without_writes(self):
        (self.game/'Game.x86_64').touch();before=self.snapshot()
        with self.assertRaises(core.InstallError):self.engine.install(self.game)
        self.assertEqual(before,self.snapshot())
    def test_receipt_from_other_platform_not_adopted(self):
        self.engine.install(self.game)
        (self.game/'Game.exe').rename(self.game/'Game.x86_64')
        with patch('core.sys.platform','linux'):
            with self.assertRaisesRegex(core.InstallError,'annen spillutgave'):self.engine.install(self.game)
    def test_configuration_comments_allowed_settings_preserved(self):
        name='BepInEx/config/BepInEx.cfg';contents=b'[Preloader]\nType = Correct\n'
        for key in self.manifest['variants']:
            p=self.bundle/key/'payload'/name;p.parent.mkdir(parents=True);p.write_bytes(contents)
            self.manifest['variants'][key]['files'][name]={'kind':'configuration','sha256':core.digest(contents),'required':{'Preloader':{'Type':'Correct'}}}
        self.save_manifest();self.engine=core.Installer(self.bundle,running=lambda _:False)
        self.engine.install(self.game)
        path=self.game/name;custom='; generated\n[Preloader]\nType = Correct\nOther = Keep\n'
        path.write_text(custom)
        self.engine.install(self.game);self.assertEqual(path.read_text(),custom)
        path.write_text(custom.replace('Correct','Other'))
        before=self.snapshot()
        with self.assertRaises(core.InstallError):self.engine.install(self.game)
        self.assertEqual(before,self.snapshot())
    def test_executable_mode_and_rollback(self):
        if os.name=='nt':self.skipTest('POSIX modes')
        name='run_bepinex.sh';content=b'#!/bin/sh\nexit 0\n'
        for key in self.manifest['variants']:
            (self.bundle/key/'payload'/name).write_bytes(content)
            self.manifest['variants'][key]['files'][name]={'kind':'loader','sha256':core.digest(content),'mode':0o755}
        self.save_manifest();self.engine=core.Installer(self.bundle,running=lambda _:False)
        self.engine.install(self.game)
        self.assertEqual(stat.S_IMODE((self.game/name).stat().st_mode),0o755)
        (self.game/name).chmod(0o644)
        self.engine.install(self.game)
        self.assertEqual(stat.S_IMODE((self.game/name).stat().st_mode),0o755)
        # A failed update restores the prior file and its permissions.
        original=self.snapshot();(self.game/name).chmod(0o644)
        real=core.atomic_write;failed=False
        def fail(path,data,**kw):
            nonlocal failed
            if path==self.game/self.engine.state_name and not failed:
                failed=True;raise OSError('receipt failed')
            return real(path,data,**kw)
        with patch('core.atomic_write',side_effect=fail):
            with self.assertRaises(OSError):self.engine.install(self.game)
        self.assertEqual(stat.S_IMODE((self.game/name).stat().st_mode),0o644)
        self.assertEqual(original,self.snapshot())
