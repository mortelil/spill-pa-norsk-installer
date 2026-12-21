"""Shared native GUI packaging, dependency notices and corresponding sources."""
from pathlib import Path
import hashlib, shutil, subprocess, sys, zipfile, importlib.metadata, tarfile, json, re
from packaging.requirements import Requirement
from .fetch_inputs import fetch
SHARED=Path(__file__).resolve().parent

def sha(data):return hashlib.sha256(data).hexdigest()

def build_options(manifest):
    mode=manifest.get('source_distribution','full')
    if mode not in ('full','libraries-only'):
        raise ValueError('Ukjent kildepakkevalg: '+str(mode))
    source_url=manifest.get('installer_source_url','')
    if mode=='libraries-only' and (not isinstance(source_url,str) or not source_url.startswith('https://')):
        raise ValueError('libraries-only krever installer_source_url til den låste felleskoden')
    packages=manifest.get('python_packages',[])
    if not isinstance(packages,list) or any(not isinstance(p,str) or not re.fullmatch(r'[A-Za-z_]\w*(\.[A-Za-z_]\w*)*',p) for p in packages):
        raise ValueError('python_packages må være en liste med Python-pakkenavn')
    excludes=manifest.get('python_excludes',[])
    if not isinstance(excludes,list) or any(not isinstance(p,str) or not re.fullmatch(r'[A-Za-z_]\w*(\.[A-Za-z_]\w*)*',p) for p in excludes):
        raise ValueError('python_excludes må være en liste med Python-pakkenavn')
    licenses=manifest.get('required_dependency_licenses',['BepInEx-MIT.txt','Doorstop-LGPL-2.1.txt'])
    if not isinstance(licenses,list) or any(not isinstance(p,str) or '/' in p or '\\' in p or ':' in p or p in ('','.','..') for p in licenses):
        raise ValueError('required_dependency_licenses må inneholde lisensfilnavn')
    return {'source_distribution':mode,'installer_source_url':source_url,
            'python_packages':packages,'python_excludes':excludes,'required_dependency_licenses':licenses}

def package_distributions(packages):
    """Resolve active wheel dependencies, including requested dependency extras."""
    if not packages:return []
    mapping=importlib.metadata.packages_distributions()
    pending=[(name,frozenset()) for package in packages
             for name in mapping.get(package.split('.')[0],[package])]
    seen=set();result={}
    while pending:
        name,extras=pending.pop()
        dist=importlib.metadata.distribution(name)
        canonical=re.sub(r'[-_.]+','-',dist.metadata['Name']).lower()
        key=(canonical,extras)
        if key in seen:continue
        seen.add(key);result[canonical]=dist
        for text in dist.requires or []:
            requirement=Requirement(text)
            if requirement.marker and not any(requirement.marker.evaluate({'extra':extra}) for extra in ('',*extras)):
                continue
            pending.append((requirement.name,frozenset(requirement.extras)))
    return [result[name] for name in sorted(result)]

def copy_package_licenses(dist, app, required=False):
    name=dist.metadata['Name'];target_root=app/'licenses'/name
    copied=False
    for file in dist.files or []:
        if not any(word in part.lower() for part in file.parts for word in ('license','copying','copyright')):
            continue
        source=dist.locate_file(file)
        if not source.is_file():continue
        relative=Path(*[part for part in file.parts if part not in ('..','.','/')])
        target=target_root/relative
        target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target);copied=True
    if not copied:
        text=dist.metadata.get('License','')
        # A short SPDX label is not a substitute for the actual license text.
        if len(text)>150 and '\n' in text:
            target_root.mkdir(parents=True,exist_ok=True)
            (target_root/'LICENSE.txt').write_text(text,encoding='utf-8');copied=True
    if required and not copied:
        raise ValueError('Mangler full lisenstekst for '+name+' '+dist.version+'. Bygg med distribusjonens komplette wheel.')

def gui_notices(root, version, slug, source_paths, app, out, options=None):
    options=build_options(options or {})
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
    libraries_only=options['source_distribution']=='libraries-only'
    suffix='bibliotek-kilder' if libraries_only else 'gui-kilder'
    sourcekit = out/f'{slug}-v{version}-{suffix}.zip'
    with zipfile.ZipFile(sourcekit, 'w', zipfile.ZIP_DEFLATED) as z:
        for item in entries:
            z.write(root/'inputs'/item['name'], item['name'], compress_type=zipfile.ZIP_STORED)
        if libraries_only:
            z.writestr('LES-MEG.txt','Uendrede Qt/PySide6-kilder og deres byggedokumentasjon.\n'
                'Installatørens låste felleskilde finnes separat på:\n'+options['installer_source_url']+'\n')
        else:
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
    # Older adapters copy the shared license under its former MIT filename.
    # Normalize both the visible notices and the bundled copy.
    for folder in (app/'licenses', app/'_internal/bundle/licenses'):
        if folder.is_dir():
            (folder/'Installer-MIT.txt').unlink(missing_ok=True)
            shutil.copyfile(SHARED/'LICENSE', folder/'Installer-GPL-3.0.txt')
    if libraries_only:
        (app/'licenses/Installer-SOURCE.txt').write_text(
            'Denne pakken bruker den publiserte fellesinstallatøren uten spillspesifikke kodeendringer.\n'
            'Låst kildeversjon: '+options['installer_source_url']+'\n',encoding='utf-8')

def build(root, version, slug, folder, prepare, source_paths=()):
    bundle,out=prepare()
    options=build_options(json.loads((bundle/'game.json').read_text(encoding='utf-8')))
    spec = root/'Spill-pa-norsk.spec'
    spec.write_text(f"""from PyInstaller.utils.hooks import collect_all
datas = [({str(bundle)!r}, 'bundle')]
binaries = []
hiddenimports = []
for package in {options['python_packages']!r}:
    package_datas, package_binaries, package_imports = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_imports
a = Analysis([{str(SHARED/'app.py')!r}], pathex=[{str(SHARED)!r}], binaries=binaries, datas=datas, hiddenimports=hiddenimports, excludes=['PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtPdf', 'PySide6.QtVirtualKeyboard'] + {options['python_excludes']!r})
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
        copy_package_licenses(importlib.metadata.distribution(package),app)
    optional_distributions=package_distributions(options['python_packages'])
    for dist in optional_distributions:
        copy_package_licenses(dist,app,required=True)
    if optional_distributions:
        (app/'licenses/python-packages.json').write_text(json.dumps([
            {'name':dist.metadata['Name'],'version':dist.version} for dist in optional_distributions],indent=2)+'\n',encoding='utf-8')
    import sysconfig
    license=Path(sysconfig.get_path('stdlib'))/'LICENSE.txt'
    if license.exists():shutil.copyfile(license,app/'licenses/Python.txt')
    gui_notices(root, version, slug, source_paths, app, out, options)
    for required in ('Python-3.12-LICENSE.txt','OpenSSL-3.0-LICENSE.txt','OpenSSL-3.5-LICENSE.txt','Installer-GPL-3.0.txt','Qt-INFO.txt',*options['required_dependency_licenses']):
        assert (app/'licenses'/required).is_file(), 'Mangler lisens: '+required
    platform='windows-x64' if sys.platform=='win32' else 'linux-x64'
    ext='zip' if sys.platform=='win32' else 'gztar'
    shutil.make_archive(str(out/f'{slug}-v{version}-{platform}'),ext,root_dir=app.parent,base_dir=app.name)
    files=sorted(p for p in out.iterdir() if p.suffix in ('.zip','.gz'))
    (out/'SHA256SUMS.txt').write_text(''.join(f'{sha(p.read_bytes())}  {p.name}\n' for p in files),encoding='utf-8')
    print('Ferdig:',platform)

