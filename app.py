"""Common graphical installer; no game-specific paths or rules in the UI."""
from pathlib import Path
import sys
import os
import json
from PySide6.QtCore import QThread, Signal, QTimer, Qt, QEvent
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QLineEdit, QFileDialog, QCheckBox, QMessageBox, QProgressBar, QComboBox, QSizePolicy)
from core import Installer, InstallError, discover_games

BUNDLE = Path(getattr(sys, '_MEIPASS', Path.cwd()/'installer'))/'bundle'
PROTON_COMMAND = 'WINEDLLOVERRIDES="winhttp=n,b" %command%'
PROTON_HELP = ('Bruk Windows-utgaven av spillet via Proton. I Steam → Egenskaper → Generelt → Startalternativer: '
    'lim inn linja nedenfor hvis feltet er tomt. Behold egne valg og legg winhttp=n,b til eksisterende '
    'WINEDLLOVERRIDES. Bruk bare én %command%. Programmet endrer ikke Steam-innstillingene.')

class WrappedHelp(QLabel):
    """Keep every wrapped line visible with desktop font and scaling settings."""
    def __init__(self, text):
        super().__init__(text)
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setMinimumHeight(max(0, self.heightForWidth(self.width())))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.FontChange:
            self.setMinimumHeight(max(0, self.heightForWidth(self.width())))

class Task(QThread):
    result = Signal(bool, str)
    def __init__(self, action, parent):
        super().__init__(parent)
        self.action = action
    def run(self):
        try:
            self.result.emit(True, self.action())
        except Exception as e:
            self.result.emit(False, str(e))

class Window(QWidget):
    def __init__(self, bundle=BUNDLE):
        super().__init__()
        self.engine = Installer(bundle)
        self.task = None
        self.setWindowTitle('Spill på norsk')
        self.resize(720, 720 if sys.platform.startswith('linux') else 540)
        self.setMinimumWidth(540)
        box = QVBoxLayout(self); box.setContentsMargins(28, 24, 28, 24); box.setSpacing(14)
        brand = QLabel('SPILL PÅ NORSK'); box.addWidget(brand)
        title = QLabel(self.engine.game['title']); font=title.font();font.setPointSize(22);font.setBold(True);title.setFont(font);box.addWidget(title)
        self.intro = QLabel(self.engine.game.get('install_help', 'Installer norsk bokmål. Alt du trenger følger med i pakken.'));self.intro.setWordWrap(True);box.addWidget(self.intro)
        box.addWidget(QLabel('Spillmappe'))
        self.detected = QComboBox(); self.detected.setAccessibleName('Spill funnet i Steam');box.addWidget(self.detected)
        row=QHBoxLayout();self.path=QLineEdit();self.path.setAccessibleName('Spillmappe');self.path.setPlaceholderText('Velg mappa der spillet er installert');row.addWidget(self.path)
        self.browse=QPushButton('Velg mappe…');self.browse.clicked.connect(self.choose);row.addWidget(self.browse);box.addLayout(row)
        self.check=QPushButton('Kontroller installasjon');self.check.clicked.connect(self.inspect);box.addWidget(self.check)
        self.status=QLabel('Velg spillmappe for å begynne.');self.status.setWordWrap(True);self.status.setTextFormat(Qt.PlainText);self.status.setAccessibleName('Status');box.addWidget(self.status)
        self.progress=QProgressBar();self.progress.setRange(0,0);self.progress.hide();box.addWidget(self.progress)
        self.closed=QCheckBox('Spillet er lukket');box.addWidget(self.closed)
        buttons=QHBoxLayout();self.install_button=QPushButton('Installer norsk');self.remove_button=QPushButton('Fjern norsk');buttons.addWidget(self.install_button);buttons.addWidget(self.remove_button);box.addLayout(buttons)
        self.install_button.clicked.connect(self.install);self.remove_button.clicked.connect(self.remove)
        self.closed.toggled.connect(self.buttons);self.path.textChanged.connect(self.changed)
        self.valid=False;self.installed=False
        if sys.platform.startswith('linux'):
            self.launch_label=QLabel('Oppstart i Steam');font=self.launch_label.font();font.setBold(True);self.launch_label.setFont(font);box.addWidget(self.launch_label)
            self.launch_help=WrappedHelp('Velg spillmappe for å vise riktig startalternativ.');box.addWidget(self.launch_help)
            self.launch_row=QWidget();command=QHBoxLayout(self.launch_row);command.setContentsMargins(0,0,0,0)
            self.launch_command=QLineEdit();self.launch_command.setReadOnly(True);self.launch_command.setAccessibleName('Steam-startalternativ');command.addWidget(self.launch_command)
            self.launch_copy=QPushButton('Kopier');self.launch_copy.clicked.connect(lambda: QApplication.clipboard().setText(self.launch_command.text()));command.addWidget(self.launch_copy);box.addWidget(self.launch_row)
            self.launch_row.setVisible(bool(self.engine.game.get('launch_command', PROTON_COMMAND)))
        self.foot=QLabel();self.foot.setWordWrap(True);box.addWidget(self.foot);self.loader_notice()
        box.addStretch()
        self.detected.currentTextChanged.connect(self.path.setText)
        self.buttons()
        QTimer.singleShot(0,self.discover)

    def discover(self):
        games=discover_games(self.engine.game)
        self.detected.addItems([str(p) for p in games])
        self.detected.setVisible(len(games) > 1)
        if games:
            self.path.setText(str(games[0]));self.inspect()
        else:
            self.status.setText('Fant ikke spillet i Steam. Velg spillmappa.')

    def choose(self):
        path=QFileDialog.getExistingDirectory(self,'Velg spillmappe',self.path.text())
        if path:
            self.path.setText(path);self.inspect()

    def changed(self):
        if hasattr(self,'launch_command'):
            self.launch_command.clear();self.launch_help.setText('Kontroller spillmappa for å vise riktig startalternativ.');self.launch_label.setText('Oppstart i Steam')
            self.launch_row.hide()
        self.valid=False;self.installed=False;self.status.setText('Kontroller spillmappa før installasjon.');self.buttons()

    def loader_notice(self):
        loader=self.engine.game.get('loader_name','BepInEx')
        self.foot.setText(loader+' og andre modder beholdes når norsk fjernes.\nForhåndsutgave · '+self.engine.game['version'])

    def buttons(self):
        busy=self.task is not None
        self.install_button.setEnabled(not busy and self.valid and self.closed.isChecked())
        self.remove_button.setEnabled(not busy and self.installed and self.closed.isChecked())
        self.install_button.setText('Oppdater norsk' if self.installed else 'Installer norsk')
        for widget in (self.path,self.browse,self.check,self.detected,self.closed):widget.setEnabled(not busy)

    def start(self, action, done):
        if self.task:return
        self.status.setText('Kontrollerer filer. Vent litt…');self.progress.show()
        self.task=Task(action,self)
        self.task.result.connect(done)
        self.task.finished.connect(self.finished)
        self.buttons();self.task.start()

    def finished(self):
        self.task.deleteLater();self.task=None;self.progress.hide();self.buttons()

    def inspect(self):
        path=self.path.text();self.valid=False;self.installed=False
        def action():
            # Removal remains possible after a game update, even if install checks fail.
            root=self.engine.folder(path,verify_game=False)
            existing=self.engine.state(root)
            try:
                self.engine.plan(path)
            except Exception as e:
                if existing:return 'REMOVE_ONLY\n'+str(e)
                raise
            return ('INSTALLED\n' if existing else 'READY\n')+'Spillet er kontrollert. '+('Norsk er allerede installert.' if existing else 'Klar til å installere norsk.')
        def done(ok,message):
            if ok:
                kind,message=message.split('\n',1);self.installed=kind in ('INSTALLED','REMOVE_ONLY');self.valid=kind!='REMOVE_ONLY'
            if hasattr(self,'launch_command'):
                if ok:
                    self.launch_label.setText(self.engine.game.get('launch_title','Steam / Proton'))
                    self.launch_help.setText(self.engine.game.get('launch_help',PROTON_HELP))
                    self.launch_command.setText(self.engine.game.get('launch_command',PROTON_COMMAND))
                    self.launch_row.setVisible(bool(self.launch_command.text()))
                else:
                    self.launch_command.clear()
                    self.launch_row.hide()
            self.loader_notice()
            self.status.setText(message)
        self.start(action,done)

    def install(self):
        path=self.path.text()
        def done(ok,msg):
            self.status.setText(msg)
            if ok:self.installed=True
            else:self.valid=False
        self.start(lambda:self.engine.install(path),done)

    def remove(self):
        loader=self.engine.game.get('loader_name','BepInEx')
        if QMessageBox.question(self,'Fjern norsk','Fjerne den norske oversettelsen? '+loader+', andre modder og lagrede spill beholdes.') != QMessageBox.Yes:return
        path=self.path.text()
        def done(ok,msg):
            self.status.setText(msg)
            if ok:self.installed=False;self.valid=False
        self.start(lambda:self.engine.uninstall(path),done)

    def closeEvent(self,event):
        if self.task:
            event.ignore()
        else:event.accept()

def verify_payload(bundle=BUNDLE):
    """Resolve every self-contained payload; never discover or open a game folder."""
    try:
        engine=Installer(bundle)
        variants=engine.catalog.get('variants',{'default':{}})
        games={name:{**engine.catalog,**variant} for name,variant in variants.items()}
        for game in games.values():
            if any(meta.get('generate',{}).get('type')=='json-items-overlay' for meta in game['files'].values()):
                raise InstallError('Denne pakken krever originale spillressurser for språkfilgenerering. '
                                   '--verify-payload åpner ikke spillmapper.')
        counts={}
        for name,game in games.items():
            engine.game=game
            counts[name]=len(engine.payload())
        print(json.dumps({'verified_payloads':sum(counts.values()),'variants':counts}))
        return 0
    except Exception as exc:
        print('Payload-kontroll feilet: '+str(exc),file=sys.stderr)
        return 1

def main(argv=None,bundle=BUNDLE):
    args=list(sys.argv if argv is None else argv)
    if '--verify-payload' in args:
        return verify_payload(bundle)
    app=QApplication(args)
    app.setApplicationName('Spill på norsk')
    app.setStyle('Fusion')
    window=Window(bundle);window.show()
    if '--smoke-test' in args:
        # Startup-only CI check: no game writes; lets pending worker complete.
        def end():
            if window.task:QTimer.singleShot(100,end)
            else:app.quit()
        QTimer.singleShot(1500,end)
    return app.exec()

if __name__=='__main__':
    sys.exit(main())
