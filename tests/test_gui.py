import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import sys,time,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from app import Window, PROTON_COMMAND
import test_core

class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def test_install_and_remove_through_buttons(self):
        fixture=test_core.InstallerTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        with patch('app.discover_games',return_value=[]):
            window=Window(fixture.bundle);window.engine.running=lambda _:False;window.show()
            self.app.processEvents();window.path.setText(str(fixture.game))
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
    def wait(self,window):
        until=time.monotonic()+15
        while window.task and time.monotonic()<until:
            self.app.processEvents();QTest.qWait(20)
        self.assertIsNone(window.task)
