from pathlib import Path
import json
import os
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import core


class ManagedLoaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.game = self.root / 'game'
        self.bundle = self.root / 'bundle'
        self.game.mkdir()
        (self.game / 'Game.exe').write_bytes(b'executable')
        self.assembly = 'Game_Data/Managed/Assembly-CSharp.dll'
        self.hooks = 'Game_Data/Managed/MMHOOK_Assembly-CSharp.dll'
        self.dependency = 'Game_Data/Managed/Mods/SFCore/SFCore.dll'
        self.translation = 'Game_Data/Managed/Mods/LanguageSupport/LanguageSupport/NO/MainMenu.txt'
        self.backup = '.spill-pa-norsk/backups/managed/' + self.assembly
        self.original = b'original game assembly'
        original = self.game / self.assembly
        original.parent.mkdir(parents=True)
        original.write_bytes(self.original)
        self.contents = {
            self.assembly: b'modding API assembly',
            self.hooks: b'modding API hooks',
            self.dependency: b'SFCore',
            self.translation: b'norsk',
        }
        self.manifest = {
            'schema': 1, 'id': 'managed', 'version': '1', 'title': 'Managed Game',
            'build': '42', 'executable': 'Game.exe', 'language_help': 'Velg norsk.',
            'steam_id': '42', 'steam_folder': 'Managed Game',
            'loader_name': 'Modding API', 'loader_markers': [self.hooks],
            'game_checks': {
                'Game.exe': core.digest(b'executable'),
                self.assembly: [core.digest(self.original), core.digest(self.contents[self.assembly])],
            },
            'files': {},
        }
        for name, content in self.contents.items():
            target = self.bundle / 'payload' / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            kind = 'translation' if name == self.translation else 'dependency' if name == self.dependency else 'loader'
            self.manifest['files'][name] = {'sha256': core.digest(content), 'kind': kind}
        self.manifest['files'][self.assembly].update(
            replace_hashes=[core.digest(self.original)], backup=self.backup)
        self.save_manifest()

    def save_manifest(self):
        (self.bundle / 'game.json').write_text(json.dumps(self.manifest))
        self.engine = core.Installer(self.bundle, running=lambda _: False)

    def snapshot(self):
        return {p.relative_to(self.game).as_posix(): p.read_bytes()
                for p in self.game.rglob('*') if p.is_file()}

    def test_install_repeat_and_remove_preserves_loader_dependencies_and_other_mods(self):
        other = self.game / 'Game_Data/Managed/Mods/Other/Other.dll'
        other.parent.mkdir(parents=True)
        other.write_bytes(b'other mod')
        other_language = self.game / 'Game_Data/Managed/Mods/LanguageSupport/LanguageSupport/SV/MainMenu.txt'
        other_language.parent.mkdir(parents=True)
        other_language.write_bytes(b'another language')

        self.engine.install(self.game)
        self.assertEqual((self.game / self.backup).read_bytes(), self.original)
        installed = self.snapshot()
        self.engine.install(self.game)
        self.assertEqual(self.snapshot(), installed)
        receipt = json.loads((self.game / self.engine.state_name).read_text())
        self.assertEqual(set(receipt['owned']), {self.translation})
        message = self.engine.uninstall(self.game)

        self.assertIn('Modding API', message)
        self.assertNotIn('BepInEx', message)
        for name in (self.assembly, self.hooks, self.dependency):
            self.assertEqual((self.game / name).read_bytes(), self.contents[name])
        self.assertFalse((self.game / self.translation).exists())
        self.assertEqual((self.game / self.backup).read_bytes(), self.original)
        self.assertEqual(other.read_bytes(), b'other mod')
        self.assertEqual(other_language.read_bytes(), b'another language')

    def test_preinstalled_matching_api_is_accepted_without_inventing_a_backup(self):
        for name in (self.assembly, self.hooks, self.dependency):
            target = self.game / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(self.contents[name])
        self.engine.install(self.game)
        self.assertFalse((self.game / self.backup).exists())
        self.assertEqual((self.game / self.translation).read_bytes(), b'norsk')

    def test_unknown_original_is_not_overwritten(self):
        (self.game / self.assembly).write_bytes(b'unknown patched assembly')
        before = self.snapshot()
        with self.assertRaises(core.InstallError):
            self.engine.install(self.game)
        self.assertEqual(self.snapshot(), before)

    def test_replacement_requires_explicit_original_hash(self):
        self.manifest['files'][self.assembly].pop('replace_hashes')
        self.manifest['files'][self.assembly].pop('backup')
        self.save_manifest()
        before = self.snapshot()
        with self.assertRaisesRegex(core.InstallError, 'overskrevet'):
            self.engine.install(self.game)
        self.assertEqual(self.snapshot(), before)

    def test_missing_or_noncanonical_backup_path_is_rejected(self):
        for backup in (None, 'original.dll', '.spill-pa-norsk/backups/another/' + self.assembly):
            with self.subTest(backup=backup):
                self.manifest['files'][self.assembly]['backup'] = backup
                self.save_manifest()
                before = self.snapshot()
                with self.assertRaisesRegex(core.InstallError, 'sikkerhetskopioppsett'):
                    self.engine.install(self.game)
                self.assertEqual(self.snapshot(), before)

    def test_altered_backup_is_not_overwritten_even_on_repeat(self):
        self.engine.install(self.game)
        (self.game / self.backup).write_bytes(b'edited backup')
        before = self.snapshot()
        with self.assertRaisesRegex(core.InstallError, 'Sikkerhetskopien'):
            self.engine.install(self.game)
        self.assertEqual(self.snapshot(), before)

    def test_existing_backup_must_match_the_original_being_replaced(self):
        second_original = b'another supported original'
        self.manifest['files'][self.assembly]['replace_hashes'].append(core.digest(second_original))
        self.save_manifest()
        backup = self.game / self.backup
        backup.parent.mkdir(parents=True)
        backup.write_bytes(second_original)
        before = self.snapshot()
        with self.assertRaisesRegex(core.InstallError, 'annen originalfil'):
            self.engine.install(self.game)
        self.assertEqual(self.snapshot(), before)

    def test_identical_existing_backup_is_reused(self):
        backup = self.game / self.backup
        backup.parent.mkdir(parents=True)
        backup.write_bytes(self.original)
        self.engine.install(self.game)
        self.assertEqual(backup.read_bytes(), self.original)

    def test_unknown_or_partial_existing_api_is_rejected(self):
        (self.game / self.hooks).write_bytes(b'other API hooks')
        before = self.snapshot()
        with self.assertRaisesRegex(core.InstallError, 'Modding API-oppsett'):
            self.engine.install(self.game)
        self.assertEqual(self.snapshot(), before)

    def test_explicit_markers_override_bepinex_default_detection(self):
        # The game adapter owns its conflict policy. The shared engine must not
        # infer BepInEx when an explicit loader marker list has been supplied.
        (self.game / 'winhttp.dll').write_bytes(b'unrelated file')
        self.assertFalse(self.engine.plan(self.game)[3])

    def test_failure_restores_original_and_removes_new_backup_and_receipt(self):
        before = self.snapshot()
        real_write = core.atomic_write
        backup_seen_before_replacement = []
        failed = False

        def fail_on_receipt(path, data, mode=None):
            nonlocal failed
            if path == self.game / self.assembly:
                backup_seen_before_replacement.append((self.game / self.backup).read_bytes())
            if path == self.game / self.engine.state_name and not failed:
                failed = True
                raise OSError('disk full')
            real_write(path, data, mode)

        with patch('core.atomic_write', side_effect=fail_on_receipt):
            with self.assertRaises(OSError):
                self.engine.install(self.game)
        self.assertTrue(backup_seen_before_replacement)
        self.assertTrue(all(data == self.original for data in backup_seen_before_replacement))
        self.assertEqual(self.snapshot(), before)

    def test_failed_install_preserves_existing_backup(self):
        backup = self.game / self.backup
        backup.parent.mkdir(parents=True)
        backup.write_bytes(self.original)
        before = self.snapshot()
        real_write = core.atomic_write
        failed = False

        def fail_on_dependency(path, data, mode=None):
            nonlocal failed
            if path == self.game / self.dependency and not failed:
                failed = True
                raise OSError('disk full')
            real_write(path, data, mode)

        with patch('core.atomic_write', side_effect=fail_on_dependency):
            with self.assertRaises(OSError):
                self.engine.install(self.game)
        self.assertEqual(self.snapshot(), before)

    @unittest.skipIf(os.name == 'nt', 'POSIX file modes')
    def test_original_mode_is_retained_in_backup(self):
        (self.game / self.assembly).chmod(0o750)
        self.engine.install(self.game)
        self.assertEqual(stat.S_IMODE((self.game / self.backup).stat().st_mode), 0o750)

    def test_game_update_blocks_install_but_allows_translation_removal(self):
        self.engine.install(self.game)
        (self.game / self.assembly).write_bytes(b'updated game')
        with self.assertRaises(core.InstallError):
            self.engine.install(self.game)
        self.engine.uninstall(self.game)
        self.assertEqual((self.game / self.assembly).read_bytes(), b'updated game')
        self.assertFalse((self.game / self.translation).exists())

    def use_downloaded_hooks(self):
        self.manifest['files'][self.hooks]['download'] = {'archive': 'api', 'member': 'hooks.dll'}
        self.save_manifest()

    def test_game_started_during_download_prevents_all_install_writes(self):
        self.use_downloaded_hooks()
        before = self.snapshot()
        started = [False]
        self.engine.running = lambda _: started[0]

        def download(metadata):
            started[0] = True
            return self.contents[self.hooks]

        with patch('payloads.PayloadResolver.resolve', side_effect=download):
            with self.assertRaisesRegex(core.InstallError, 'Lukk spillet'):
                self.engine.install(self.game)
        self.assertEqual(self.snapshot(), before)

    def test_game_updated_during_download_is_rechecked_before_writing(self):
        self.use_downloaded_hooks()
        expected = self.snapshot()
        expected['Game.exe'] = b'updated executable'

        def download(metadata):
            (self.game / 'Game.exe').write_bytes(expected['Game.exe'])
            return self.contents[self.hooks]

        with patch('payloads.PayloadResolver.resolve', side_effect=download):
            with self.assertRaisesRegex(core.InstallError, 'støttet bygg'):
                self.engine.install(self.game)
        self.assertEqual(self.snapshot(), expected)

    def test_selected_variant_changed_during_download_is_rejected(self):
        self.use_downloaded_hooks()
        self.manifest['variants'] = {
            'windows': {'executable': 'Game.exe'},
            'native': {
                'executable': 'NativeGame',
                'game_checks': {'NativeGame': core.digest(b'native executable')},
            },
        }
        self.save_manifest()
        expected = self.snapshot()
        del expected['Game.exe']
        expected['NativeGame'] = b'native executable'

        def download(metadata):
            (self.game / 'Game.exe').unlink()
            (self.game / 'NativeGame').write_bytes(b'native executable')
            return self.contents[self.hooks]

        with patch('payloads.PayloadResolver.resolve', side_effect=download):
            with self.assertRaisesRegex(core.InstallError, 'spillutgaven ble endret'):
                self.engine.install(self.game)
        self.assertEqual(self.snapshot(), expected)

    def test_game_started_after_plan_is_checked_before_transaction(self):
        before = self.snapshot()
        started = [False]
        self.engine.running = lambda _: started[0]
        original_plan = self.engine.plan

        def plan(folder):
            result = original_plan(folder)
            started[0] = True
            return result

        with patch.object(self.engine, 'plan', side_effect=plan):
            with self.assertRaisesRegex(core.InstallError, 'Lukk spillet'):
                self.engine.install(self.game)
        self.assertEqual(self.snapshot(), before)


if __name__ == '__main__':
    unittest.main()
