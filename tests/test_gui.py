import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import sys,time,unittest,json,io
from contextlib import ExitStack,redirect_stdout,redirect_stderr
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from app import Window, PROTON_COMMAND, main
import test_core
import test_variants
import test_payloads

class PayloadCommandTests(unittest.TestCase):
    def fixture(self,kind=test_core.InstallerTests):
        fixture=kind();fixture.setUp();self.addCleanup(fixture.doCleanups)
        return fixture

    def run_command(self,fixture):
        before=fixture.snapshot();out=io.StringIO();err=io.StringIO()
        with ExitStack() as stack:
            guards=[stack.enter_context(patch(name,side_effect=AssertionError(name+' must not run')))
                    for name in ('app.QApplication','app.Window','app.discover_games',
                                 'app.Installer.folder','app.Installer.select','app.Installer.install')]
            stack.enter_context(redirect_stdout(out));stack.enter_context(redirect_stderr(err))
            result=main(['Spill-pa-norsk','--verify-payload'],fixture.bundle)
            for guard in guards:guard.assert_not_called()
        self.assertEqual(before,fixture.snapshot())
        return result,out.getvalue(),err.getvalue()

    def test_all_variants_verified_without_gui_or_game_access(self):
        fixture=self.fixture(test_variants.VariantTests)
        result,out,err=self.run_command(fixture)
        self.assertEqual(result,0,err)
        self.assertEqual(json.loads(out),{'verified_payloads':8,'variants':{'windows':4,'linux':4}})
        # An invalid payload in a variant unused on this host must still fail CI.
        (fixture.bundle/'linux/payload/winhttp.dll').write_bytes(b'corrupt')
        result,out,err=self.run_command(fixture)
        self.assertEqual(result,1)
        self.assertEqual(out,'')
        self.assertIn('skadet',err)

    def test_downloaded_payload_uses_resolver_and_cache(self):
        fixture=self.fixture();data=b'downloaded dependency'
        archive=test_payloads.zipped('mod.dll',data)
        fixture.manifest['downloads']={'mod':{'url':'https://example.org/mod.zip',
                                             'sha256':test_core.core.digest(archive)}}
        fixture.manifest['files']['Mods/mod.dll']={'kind':'loader','sha256':test_core.core.digest(data),
            'download':{'archive':'mod','member':'mod.dll'}}
        fixture.save_manifest();response=io.BytesIO(archive)
        response.geturl=lambda:'https://example.org/mod.zip'
        with patch.dict(os.environ,{'SPILL_PA_NORSK_CACHE':str(fixture.root/'cache')}), \
                patch('payloads.urllib.request.urlopen',return_value=response) as download:
            for _ in range(2):
                result,out,err=self.run_command(fixture)
                self.assertEqual(result,0,err)
                self.assertEqual(json.loads(out)['verified_payloads'],5)
            download.assert_called_once()
        self.assertFalse((fixture.game/'Mods').exists())

    def test_game_dependent_payload_rejected_before_resolution(self):
        fixture=self.fixture()
        fixture.manifest['files']['lang.json']={'kind':'translation','sha256':'0'*64,
            'generate':{'type':'json-items-overlay'}}
        fixture.save_manifest()
        with patch('app.Installer.payload') as payload:
            result,out,err=self.run_command(fixture)
            payload.assert_not_called()
        self.assertEqual(result,1)
        self.assertEqual(out,'')
        self.assertIn('--verify-payload åpner ikke spillmapper',err)

class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def test_install_and_remove_through_buttons(self):
        fixture=test_core.InstallerTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        with patch('app.discover_games',return_value=[]):
            window=Window(fixture.bundle);window.engine.running=lambda _:False;window.show()
            self.app.processEvents();window.path.setText(str(fixture.game))
            self.assertIn('BepInEx og andre modder beholdes',window.foot.text())
            QTest.mouseClick(window.check,Qt.LeftButton)
            self.wait(window)
            if sys.platform.startswith('linux'):
                self.assertEqual(window.launch_command.text(),PROTON_COMMAND)
                self.assertIn('Programmet endrer ikke Steam-innstillingene.',window.launch_help.text())
            self.assertFalse(window.install_button.isEnabled())
            window.closed.setChecked(True)
            self.assertTrue(window.install_button.isEnabled())
            QTest.mouseClick(window.install_button,Qt.LeftButton)
            self.wait(window)
            self.assertTrue((fixture.game/'BepInEx/plugins/Norsk/lang.txt').exists())
            self.assertTrue(window.remove_button.isEnabled())
            with patch.object(QMessageBox,'question',return_value=QMessageBox.Yes):
                QTest.mouseClick(window.remove_button,Qt.LeftButton)
            self.wait(window)
            self.assertFalse((fixture.game/'BepInEx/plugins/Norsk/lang.txt').exists())
            self.assertIn('fjernet',window.status.text())
            window.close()
    def test_managed_loader_help_without_start_command(self):
        fixture=test_core.InstallerTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        manifest=fixture.bundle/'game.json'
        game=json.loads(manifest.read_text())
        game.update(loader_name='Modding API',install_help='Installer norsk bokmål. Første installasjon krever internett.',
                    launch_command='',launch_help='Bruk Windows-utgaven gjennom Proton. Ingen startalternativer kreves.')
        manifest.write_text(json.dumps(game))
        with patch('app.discover_games',return_value=[]):
            window=Window(fixture.bundle);window.engine.running=lambda _:False;window.show()
            self.addCleanup(window.close)
            self.app.processEvents();window.path.setText(str(fixture.game))
            QTest.mouseClick(window.check,Qt.LeftButton);self.wait(window)
            self.assertTrue(window.valid)
            self.assertIn('Første installasjon krever internett.',window.intro.text())
            self.assertIn('Modding API og andre modder beholdes',window.foot.text())
            self.assertNotIn('BepInEx',window.foot.text())
            if sys.platform.startswith('linux'):
                self.assertTrue(window.launch_help.isVisible())
                self.assertIn('Ingen startalternativer kreves.',window.launch_help.text())
                self.assertEqual(window.launch_command.text(),'')
                self.assertFalse(window.launch_row.isVisible())
                self.assertFalse(window.launch_copy.isVisible())
            with patch.object(QMessageBox,'question',return_value=QMessageBox.No) as question:
                window.remove()
            self.assertIn('Modding API, andre modder og lagrede spill beholdes.',question.call_args.args[2])
    def wait(self,window):
        until=time.monotonic()+15
        while window.task and time.monotonic()<until:
            self.app.processEvents();QTest.qWait(20)
        self.assertIsNone(window.task)
