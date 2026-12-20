"""Generated language files must be verified before any writes and owned on removal."""
import json
import test_core
import core

class GeneratedTests(test_core.InstallerTests):
    def setUp(self):
        super().setUp()
        self.source='tables/english.json';self.target='tables/norwegian.json'
        original=json.dumps({'items':[{'key':'START','value':'Begin'},{'key':'KEEP','value':'Original'}]}).encode()
        p=self.game/self.source;p.parent.mkdir();p.write_bytes(original)
        patch=json.dumps({'endringer':[[0,'Begynn']]}).encode()
        (self.bundle/'translation.json').write_bytes(patch)
        output=json.dumps({'items':[{'key':'START','value':'Begynn'},{'key':'KEEP','value':'Original'}]},ensure_ascii=False,indent=2).encode()
        self.expected=output
        self.manifest['game_checks'][self.source]=core.digest(original)
        self.manifest['files'][self.target]={'kind':'translation','sha256':core.digest(output),'generate':{'type':'json-items-overlay','source':self.source,'patch':'translation.json','patch_sha256':core.digest(patch)}}
        self.save_manifest();self.engine=core.Installer(self.bundle,running=lambda _:False)
    def test_generated_install_remove(self):
        original=(self.game/self.source).read_bytes()
        self.engine.install(self.game)
        self.assertEqual((self.game/self.target).read_bytes(),self.expected)
        self.engine.uninstall(self.game)
        self.assertFalse((self.game/self.target).exists())
        self.assertEqual((self.game/self.source).read_bytes(),original)
    def test_corrupt_patch_no_writes(self):
        before=self.snapshot();(self.bundle/'translation.json').write_bytes(b'bad')
        with self.assertRaises(core.InstallError):self.engine.install(self.game)
        self.assertEqual(before,self.snapshot())
    def test_wrong_generated_hash_no_writes(self):
        self.manifest['files'][self.target]['sha256']='bad';self.save_manifest()
        before=self.snapshot()
        with self.assertRaises(core.InstallError):core.Installer(self.bundle,running=lambda _:False).install(self.game)
        self.assertEqual(before,self.snapshot())
    def test_changed_source_still_allows_removal(self):
        self.engine.install(self.game);(self.game/self.source).write_bytes(b'updated')
        self.engine.uninstall(self.game)
        self.assertEqual((self.game/self.source).read_bytes(),b'updated')
    def test_manual_generated_adoption_and_edited_file_rejection(self):
        (self.game/self.target).write_bytes(self.expected)
        self.engine.install(self.game)
        (self.game/self.target).write_bytes(b'edited');before=self.snapshot()
        for action in (self.engine.install,self.engine.uninstall):
            with self.assertRaises(core.InstallError):action(self.game)
            self.assertEqual(before,self.snapshot())
