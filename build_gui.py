"""Shared native GUI packaging, dependency notices and corresponding sources."""
from pathlib import Path
import hashlib, shutil, subprocess, sys, zipfile, importlib.metadata, tarfile
from .fetch_inputs import fetch
SHARED=Path(__file__).resolve().parent

def sha(data):return hashlib.sha256(data).hexdigest()

def gui_notices(root, version, slug, source_paths, app, out):
    entries = fetch(SHARED, 'gui-sources.lock.json', root/'inputs')
    for item in entries:
        archive = root/'inputs'/item['name']
        with tarfile.open(archive, 'r:gz') as tar:
            for member in tar.getmembers():
                parts = Path(member.name).parts
                if not member.isfile() or '..' in parts or Path(member.name).is_absolute():
                    continue
                leaf = parts[-1].lower()
                if any(word in leaf for word in ('license', 'copying', 'copyright')) or 'LICENSES' in parts:
                    if member.size > 2_000_000: continue
                    target = app/'licenses/Qt-sources'/member.name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(tar.extractfile(member).read())
    sourcekit = out/f'{slug}-v{version}-gui-kilder.zip'
    with zipfile.ZipFile(sourcekit, 'w', zipfile.ZIP_DEFLATED) as z:
        for item in entries:
            z.write(root/'inputs'/item['name'], item['name'], compress_type=zipfile.ZIP_STORED)
        # Include the pinned common source alongside the game's build adapter.
        for p in sorted(SHARED.rglob('*')):
            rel=p.relative_to(SHARED)
            if p.is_file() and not any(x.startswith('.') or x in ('__pycache__','inputs') for x in rel.parts):
                if p.suffix in ('.py','.json','.md','.txt','.yml') or p.name=='LICENSE':
                    z.write(p, 'installer/shared/'+rel.as_posix())
        for p in sorted(root.glob('*')):
            if p.is_file() and p.suffix in ('.py','.json','.md','.txt'):
                z.write(p, 'installer/'+p.name)
        for pattern in source_paths:
            for p in sorted(root.parent.glob(pattern)):
                if p.is_file():z.write(p,p.relative_to(root.parent).as_posix())
    (app/'licenses/Qt-INFO.txt').write_text(
        'Qt/PySide6 6.10.1 er inkludert som separate dynamiske biblioteker under LGPL-3.0. '
        'Lisensene ligger i Qt-sources/. Tilsvarende kildekode og byggeskript leveres ved siden av '
        'programnedlastingen i '+sourcekit.name+'. Bibliotekene kan erstattes i _internal/ '
        '(på Linux også under PySide6/Qt/lib). Det er tillatt å modifisere og undersøke programmet '
        'for å feilsøke egne endringer i disse bibliotekene. Se kildearkivenes README og byggedokumentasjon.\n',
        encoding='utf-8')
    shutil.copyfile(SHARED/'LICENSE', app/'licenses/Installer-MIT.txt')

def build(root, version, slug, folder, prepare, source_paths=()):
    bundle,out=prepare()
    spec = root/'Spill-pa-norsk.spec'
    spec.write_text(f"""a = Analysis([{str(SHARED/'app.py')!r}], pathex=[{str(SHARED)!r}], binaries=[], datas=[({str(bundle)!r}, 'bundle')], hiddenimports=[], excludes=['PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtPdf', 'PySide6.QtVirtualKeyboard'])
# Widgets-only UI: discard optional plugins that pull in unrelated Qt modules.
blocked = ('qt6qml', 'qt6quick', 'qt6virtualkeyboard', 'qt6pdf', 'qvirtualkeyboard', 'qpdf')
a.binaries = [entry for entry in a.binaries if not any(x in entry[0].lower() for x in blocked)]
a.datas = [entry for entry in a.datas if not any(x in entry[0].lower() for x in blocked)]
# Use host desktop libraries on Linux; do not redistribute arbitrary distro libraries.
import sys
if sys.platform.startswith('linux'):
    a.binaries = [e for e in a.binaries if not e[1].startswith(('/lib/', '/usr/lib/')) or 'libpython' in e[0] or e[2] == 'EXTENSION']
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='Spill-pa-norsk', debug=False, strip=False, upx=False, console=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name={folder!r})
""", encoding='utf-8')
    subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm','--clean','--distpath',str(root/'native'),'--workpath',str(root/'build'),str(spec)],check=True)
    app=root/'native'/folder
    # Distribution/source material outside the executable for easy access and replacement.
    shutil.copytree(bundle/'licenses',app/'licenses',dirs_exist_ok=True)
    shutil.copytree(bundle/'sources',app/'sources',dirs_exist_ok=True)
    shutil.copyfile(bundle/'THIRD-PARTY-NOTICES.txt',app/'THIRD-PARTY-NOTICES.txt')
    shutil.copyfile(root/'BRUK.md',app/'LES-MEG.md')
    # Include Python/Qt/runtime notices supplied by their wheels.
    for package in ('PySide6','PySide6_Essentials','shiboken6','psutil','pyinstaller'):
        dist=importlib.metadata.distribution(package)
        for f in dist.files or []:
            if any('license' in part.lower() or 'copying' in part.lower() for part in f.parts) and dist.locate_file(f).is_file():
                target=app/'licenses'/package/str(f).replace('../','')
                target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(dist.locate_file(f),target)
    import sysconfig
    license=Path(sysconfig.get_path('stdlib'))/'LICENSE.txt'
    if license.exists():shutil.copyfile(license,app/'licenses/Python.txt')
    gui_notices(root, version, slug, source_paths, app, out)
    for required in ('Python-3.12-LICENSE.txt','OpenSSL-3.0-LICENSE.txt','OpenSSL-3.5-LICENSE.txt','BepInEx-MIT.txt','Doorstop-LGPL-2.1.txt','Installer-MIT.txt','Qt-INFO.txt'):
        assert (app/'licenses'/required).is_file(), 'Mangler lisens: '+required
    platform='windows-x64' if sys.platform=='win32' else 'linux-x64'
    ext='zip' if sys.platform=='win32' else 'gztar'
    shutil.make_archive(str(out/f'{slug}-v{version}-{platform}'),ext,root_dir=app.parent,base_dir=app.name)
    files=sorted(p for p in out.iterdir() if p.suffix in ('.zip','.gz'))
    (out/'SHA256SUMS.txt').write_text(''.join(f'{sha(p.read_bytes())}  {p.name}\n' for p in files),encoding='utf-8')
    print('Ferdig:',platform)

