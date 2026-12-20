from pathlib import Path
import json,sys,tempfile,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import core

class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.bundle=self.root/'bundle';self.game=self.root/'game';self.game.mkdir()
        (self.game/'Game.exe').write_bytes(b'exe');(self.game/'original').write_bytes(b'original')
        self.content={'winhttp.dll':b'loader','doorstop_config.ini':b'config','BepInEx/core/BepInEx.dll':b'core','BepInEx/plugins/Norsk/lang.txt':b'norsk'}
        self.manifest={'id':'test','version':'1','title':'Test','build':'42','executable':'Game.exe','language_help':'Velg norsk.','steam_id':'42','steam_folder':'Test','game_checks':{'original':core.digest(b'original')},'conflicts':['version.dll'],'files':{n:{'sha256':core.digest(v),'kind':'translation' if '/plugins/' in n else 'loader'} for n,v in self.content.items()}}
        for n,v in self.content.items():
            p=self.bundle/'payload'/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(v)
        self.save_manifest();self.engine=core.Installer(self.bundle,running=lambda _:False)
    def save_manifest(self):
        (self.bundle/'game.json').write_text(json.dumps(self.manifest))
    def snapshot(self):
        return {str(p.relative_to(self.game)):p.read_bytes() for p in self.game.rglob('*') if p.is_file()}
    def test_install_repeat_remove_preserves_loader_other_mods(self):
        other=self.game/'BepInEx/plugins/Other.dll';other.parent.mkdir(parents=True);other.write_bytes(b'other')
        self.engine.install(self.game);self.engine.install(self.game);self.engine.uninstall(self.game)
        self.assertEqual(other.read_bytes(),b'other');self.assertEqual((self.game/'original').read_bytes(),b'original')
        self.assertTrue((self.game/'winhttp.dll').exists());self.assertFalse((self.game/'BepInEx/plugins/Norsk/lang.txt').exists())
    def test_changed_translation_not_removed_or_overwritten(self):
        self.engine.install(self.game);(self.game/'BepInEx/plugins/Norsk/lang.txt').write_bytes(b'edited');before=self.snapshot()
        for action in (self.engine.install,self.engine.uninstall):
            with self.assertRaises(core.InstallError):action(self.game)
            self.assertEqual(before,self.snapshot())
    def test_updated_game_allows_uninstall_not_install(self):
        self.engine.install(self.game);(self.game/'original').write_bytes(b'updated')
        with self.assertRaises(core.InstallError):self.engine.install(self.game)
        self.engine.uninstall(self.game)
    def test_unknown_loader_untouched(self):
        (self.game/'winhttp.dll').write_bytes(b'otherloader');before=self.snapshot()
        with self.assertRaises(core.InstallError):self.engine.install(self.game)
        self.assertEqual(before,self.snapshot())
    def test_running_game(self):
        self.engine.running=lambda _:True
        with self.assertRaisesRegex(core.InstallError,'Lukk spillet'):self.engine.install(self.game)
    def test_corrupt_payload(self):
        (self.bundle/'payload/winhttp.dll').write_bytes(b'corrupt')
        with self.assertRaisesRegex(core.InstallError,'skadet'):self.engine.install(self.game)
    def test_update(self):
        self.engine.install(self.game)
        p='BepInEx/plugins/Norsk/lang.txt';(self.bundle/'payload'/p).write_bytes(b'new')
        self.manifest['files'][p]['sha256']=core.digest(b'new');self.manifest['version']='2';self.save_manifest()
        core.Installer(self.bundle,running=lambda _:False).install(self.game)
        self.assertEqual((self.game/p).read_bytes(),b'new')
        self.engine.uninstall(self.game)
    def test_write_failure_rolls_back(self):
        before=self.snapshot();real=core.atomic_write;calls=[]
        def fail(path,data):
            if path.is_relative_to(self.game) and 'recovery-' not in str(path):
                calls.append(path)
                if len(calls)==2:raise OSError('disk full')
            real(path,data)
        with patch('core.atomic_write',side_effect=fail):
            with self.assertRaises(OSError):self.engine.install(self.game)
        self.assertEqual(before,self.snapshot())
    def test_update_failure_rolls_back(self):
        self.engine.install(self.game);before=self.snapshot();real=core.atomic_write
        p='BepInEx/plugins/Norsk/lang.txt';(self.bundle/'payload'/p).write_bytes(b'new')
        self.manifest['files'][p]['sha256']=core.digest(b'new');self.save_manifest();engine=core.Installer(self.bundle,running=lambda _:False)
        failed=False
        def fail(path,data):
            nonlocal failed
            if path==self.game/engine.state_name and not failed:failed=True;raise OSError('failed receipt')
            real(path,data)
        with patch('core.atomic_write',side_effect=fail):
            with self.assertRaises(OSError):engine.install(self.game)
        self.assertEqual(before,self.snapshot())
    def test_uninstall_failure_rolls_back(self):
        self.engine.install(self.game);before=self.snapshot();real=Path.unlink;failed=False
        def fail(path,*a,**kw):
            nonlocal failed
            if path==self.game/self.engine.state_name and not failed:failed=True;raise OSError('locked')
            return real(path,*a,**kw)
        with patch.object(Path,'unlink',fail):
            with self.assertRaises(OSError):self.engine.uninstall(self.game)
        self.assertEqual(before,self.snapshot())
    def test_symlink_blocked(self):
        target=self.root/'elsewhere';target.mkdir()
        try:(self.game/'BepInEx').symlink_to(target,target_is_directory=True)
        except OSError:self.skipTest('Symlink privilege unavailable')
        with self.assertRaises(core.InstallError):self.engine.install(self.game)
        self.assertFalse(list(target.iterdir()))
    def test_traversal_receipt_blocked(self):
        self.engine.install(self.game);p=self.game/self.engine.state_name;s=json.loads(p.read_text());s['owned']['../elsewhere']='hash';p.write_text(json.dumps(s))
        with self.assertRaises(core.InstallError):self.engine.uninstall(self.game)
    def test_stale_lock(self):
        lock=self.game/self.engine.lock_name;lock.parent.mkdir();lock.write_text('interrupted')
        with self.assertRaisesRegex(core.InstallError,'avbrutt'):self.engine.install(self.game)
    def test_identical_manual_translation_adopted(self):
        p='BepInEx/plugins/Norsk/lang.txt';dest=self.game/p;dest.parent.mkdir(parents=True);dest.write_bytes(self.content[p])
        self.engine.install(self.game);self.engine.uninstall(self.game);self.assertFalse(dest.exists())
    def test_steam_library_discovery(self):
        steam=self.root/'steam';(steam/'steamapps').mkdir(parents=True);external=self.root/'other library'
        g=external/'steamapps/common/Test';g.mkdir(parents=True);(g/'Game.exe').touch()
        vdf='"libraryfolders" { "1" { "path" '+json.dumps(str(external))+' } }'
        (steam/'steamapps/libraryfolders.vdf').write_text(vdf)
        self.assertEqual(core.discover_games(self.manifest,[steam]),[g.resolve()])
    def test_bad_game_no_writes(self):
        (self.game/'original').write_bytes(b'wrong');before=self.snapshot()
        with self.assertRaises(core.InstallError):self.engine.install(self.game)
        self.assertEqual(before,self.snapshot())

if __name__=='__main__':unittest.main()
