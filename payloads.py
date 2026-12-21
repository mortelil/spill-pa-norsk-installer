"""Optional, checksum-pinned dependencies prepared before any game writes."""
from pathlib import Path
import gzip
import hashlib
import io
import importlib
import json
import os
import tempfile
import urllib.request
import zipfile


def sha(data):
    return hashlib.sha256(data).hexdigest()


def cache_directory():
    override = os.environ.get('SPILL_PA_NORSK_CACHE')
    if override:
        return Path(override)
    if os.name == 'nt':
        base = Path(os.environ.get('LOCALAPPDATA', Path.home()/'AppData/Local'))
    else:
        base = Path(os.environ.get('XDG_CACHE_HOME', Path.home()/'.cache'))
    return base/'spill-pa-norsk'


def migrate_font(data, transform):
    # Build-time and install-time transforms use the same pinned UnityPy/lz4 versions.
    # Only games opting into this recipe ask PyInstaller to bundle UnityPy.
    UnityPy = importlib.import_module('UnityPy')
    lz4 = importlib.import_module('lz4')
    if (UnityPy.__version__, lz4.__version__, lz4.library_version_string()) != (
            transform['unitypy'], transform['lz4'], transform['lz4_library']):
        raise ValueError('Fontklargjøringen krever de låste bibliotekversjonene.')
    if (transform['from'], transform['to'], transform['packer']) != ('TMPro', 'TMProOld', 'lz4'):
        raise ValueError('Ukjent fonttilpasning.')
    env = UnityPy.load(data)
    scripts = [obj for obj in env.objects if obj.type.name == 'MonoScript']
    if len(scripts) != 1:
        raise ValueError('Uventet fontpakke')
    script = scripts[0].read()
    if (script.m_ClassName, script.m_Namespace, script.m_AssemblyName) != (
            'TMP_FontAsset', 'TMPro', 'Assembly-CSharp.dll'):
        raise ValueError('Uventet fontversjon')
    script.m_Namespace = 'TMProOld'
    script.save()
    return env.file.save(packer='lz4')


class PayloadResolver:
    def __init__(self, bundle, manifest, safe_path, error_type, cache=None):
        self.bundle = Path(bundle)
        self.manifest = manifest
        self.safe_path = safe_path
        self.error = error_type
        self.cache = Path(cache) if cache is not None else cache_directory()

    def checked(self, data, expected):
        if sha(data) != expected:
            raise self.error('En avhengighet har feil kontrollsum. Ingen spillfiler er endret.')
        return data

    def cached(self, expected, produce):
        if len(expected) != 64 or any(c not in '0123456789abcdef' for c in expected):
            raise self.error('Ugyldig kontrollsum i installasjonspakken.')
        self.cache.mkdir(parents=True, exist_ok=True)
        path = self.cache/expected
        if path.is_file():
            data = path.read_bytes()
            if sha(data) == expected:
                return data
        data = self.checked(produce(), expected)
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.cache, delete=False) as f:
                temp = Path(f.name)
                f.write(data)
            os.replace(temp, path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
        return data

    def archive(self, spec):
        def download():
            url = spec['url']
            if not url.startswith('https://'):
                raise self.error('Avhengigheter må hentes over HTTPS.')
            limit = spec.get('max_bytes', 100_000_000)
            request = urllib.request.Request(url, headers={'User-Agent': 'Spill-pa-norsk-installer'})
            with urllib.request.urlopen(request, timeout=90) as response:
                if not response.geturl().startswith('https://'):
                    raise self.error('Usikker videresending ved nedlasting.')
                data = response.read(limit + 1)
            if len(data) > limit:
                raise self.error('Nedlastingen er større enn forventet.')
            return data
        return self.cached(spec['sha256'], download)

    def member(self, spec, member):
        with zipfile.ZipFile(io.BytesIO(self.archive(spec))) as archive:
            matches = [i for i in archive.infolist() if i.filename == member]
            if len(matches) != 1 or matches[0].is_dir() or matches[0].file_size > 256_000_000:
                raise self.error('Uventet fil i avhengighetspakken.')
            # Read a named member only; never extract paths from downloaded archives.
            return archive.read(matches[0])

    def resource_template(self, spec):
        recipe_data = self.safe_path(self.bundle, spec['recipe']).read_bytes()
        self.checked(recipe_data, spec['recipe_sha256'])
        recipe = json.loads(recipe_data)
        if recipe['schema'] != 1 or recipe['transform']['name'] != 'unity-font-namespace':
            raise self.error('Ukjent lokal tilpasning.')
        target = recipe['target']

        def prepare():
            source = recipe['source']
            original = self.checked(self.member(source, source['member']), source['dll_sha256'])
            resource = source['resource']
            start, length = resource['offset'], resource['length']
            if start < 0 or length <= 0 or start + length > len(original):
                raise self.error('Ugyldig fontressurs i originalpakken.')
            font = self.checked(original[start:start + length], resource['sha256'])
            migrated = self.checked(migrate_font(font, recipe['transform']), target['resource']['sha256'])

            template = recipe['template']
            packed = self.checked(self.safe_path(self.bundle, template['file']).read_bytes(), template['sha256'])
            size = template['expanded_size']
            if not 0 < size <= 256_000_000:
                raise self.error('Ugyldig størrelse på modmalen.')
            with gzip.GzipFile(fileobj=io.BytesIO(packed)) as stream:
                data = bytearray(self.checked(stream.read(size + 1), template['expanded_sha256']))
            start, length = target['resource']['offset'], target['resource']['length']
            if len(data) != size or start < 0 or start + length > size or len(migrated) != length:
                raise self.error('Modmalen og fontpakken passer ikke sammen.')
            if any(data[start:start + length]):
                raise self.error('Modmalen skal ikke inneholde fontdata.')
            data[start:start + length] = migrated
            return bytes(data)

        return self.cached(target['sha256'], prepare)

    def resolve(self, metadata):
        try:
            if 'download' in metadata:
                spec = metadata['download']
                return self.member(self.manifest['downloads'][spec['archive']], spec['member'])
            return self.resource_template(metadata['generate'])
        except self.error:
            raise
        except Exception as exc:
            raise self.error('Kunne ikke klargjøre avhengighetene. Kontroller nettforbindelsen og prøv igjen. '
                             'Ingen spillfiler er endret. '+str(exc)) from exc
