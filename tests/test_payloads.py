from pathlib import Path
import gzip
import io
import json
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import core
import payloads


def zipped(name, content):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as archive:
        archive.writestr(name, content)
    return stream.getvalue()


class PayloadTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.spec = {'url': 'https://example.org/mod.zip', 'sha256': core.digest(zipped('mod.dll', b'mod'))}
        self.resolver = payloads.PayloadResolver(
            self.root, {'downloads': {'mod': self.spec}}, core.safe_path, core.InstallError,
            cache=self.root/'cache')

    def response(self, data):
        response = io.BytesIO(data)
        response.geturl = lambda: self.spec['url']
        return response

    def test_verified_download_is_reused_offline(self):
        with patch('payloads.urllib.request.urlopen', return_value=self.response(zipped('mod.dll', b'mod'))) as download:
            self.assertEqual(self.resolver.resolve({'download': {'archive': 'mod', 'member': 'mod.dll'}}), b'mod')
            self.assertEqual(self.resolver.resolve({'download': {'archive': 'mod', 'member': 'mod.dll'}}), b'mod')
            self.assertEqual(download.call_count, 1)

    def test_bad_download_is_not_cached(self):
        with patch('payloads.urllib.request.urlopen', return_value=self.response(b'wrong')):
            with self.assertRaisesRegex(core.InstallError, 'kontrollsum'):
                self.resolver.archive(self.spec)
        self.assertFalse((self.resolver.cache/self.spec['sha256']).exists())

    def test_corrupt_cache_is_replaced_only_with_verified_content(self):
        self.resolver.cache.mkdir()
        target = self.resolver.cache/self.spec['sha256']
        target.write_bytes(b'corrupted')
        content = zipped('mod.dll', b'mod')
        with patch('payloads.urllib.request.urlopen', return_value=self.response(content)):
            self.assertEqual(self.resolver.archive(self.spec), content)
        self.assertEqual(target.read_bytes(), content)

    def test_non_https_download_rejected(self):
        with self.assertRaisesRegex(core.InstallError, 'HTTPS'):
            self.resolver.archive({**self.spec, 'url': 'http://example.org/mod.zip'})

    def test_size_limit_rejected_before_cache(self):
        with patch('payloads.urllib.request.urlopen', return_value=self.response(b'12345')):
            with self.assertRaisesRegex(core.InstallError, 'større'):
                self.resolver.archive({**self.spec, 'max_bytes': 4})

    def test_missing_or_duplicate_zip_member_rejected(self):
        for content in (zipped('other', b'x'), self.duplicate_archive()):
            with self.subTest(content=core.digest(content)), patch.object(self.resolver, 'archive', return_value=content):
                with self.assertRaisesRegex(core.InstallError, 'Uventet fil'):
                    self.resolver.member(self.spec, 'mod.dll')

    def duplicate_archive(self):
        import warnings
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w') as archive, warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            archive.writestr('mod.dll', b'a')
            archive.writestr('mod.dll', b'b')
        return stream.getvalue()

    def recipe(self, template=b'CODE\0\0\0TAIL'):
        original = b'HEADERoldEND'
        result = b'CODEnewTAIL'
        packed = gzip.compress(template, mtime=0)
        (self.root/'template.gz').write_bytes(packed)
        recipe = {
            'schema': 1, 'transform': {'name': 'unity-font-namespace'},
            'source': {**self.spec, 'member': 'mod.dll', 'dll_sha256': core.digest(original),
                       'resource': {'offset': 6, 'length': 3, 'sha256': core.digest(b'old')}},
            'target': {'sha256': core.digest(result), 'resource': {
                'offset': 4, 'length': 3, 'sha256': core.digest(b'new')}},
            'template': {'file': 'template.gz', 'sha256': core.digest(packed),
                         'expanded_size': len(template), 'expanded_sha256': core.digest(template)}
        }
        data = json.dumps(recipe).encode()
        (self.root/'recipe.json').write_bytes(data)
        return original, result, {'generate': {'type': 'dotnet-resource-template',
                'recipe': 'recipe.json', 'recipe_sha256': core.digest(data)}}

    def test_template_restored_with_local_resource_then_reused_offline(self):
        original, result, metadata = self.recipe()
        with patch.object(self.resolver, 'member', return_value=original), patch('payloads.migrate_font', return_value=b'new') as migrate:
            self.assertEqual(self.resolver.resolve(metadata), result)
            self.assertEqual(self.resolver.resolve(metadata), result)
            self.assertEqual(migrate.call_count, 1)

    def test_template_with_bundled_resource_is_rejected(self):
        original, _, metadata = self.recipe(b'CODEbadTAIL')
        with patch.object(self.resolver, 'member', return_value=original), patch('payloads.migrate_font', return_value=b'new'):
            with self.assertRaisesRegex(core.InstallError, 'ikke inneholde fontdata'):
                self.resolver.resolve(metadata)

    def test_wrong_resource_transform_is_rejected(self):
        original, _, metadata = self.recipe()
        with patch.object(self.resolver, 'member', return_value=original), patch('payloads.migrate_font', return_value=b'bad'):
            with self.assertRaisesRegex(core.InstallError, 'kontrollsum'):
                self.resolver.resolve(metadata)

    def test_recipe_tampering_is_rejected_before_download(self):
        _, _, metadata = self.recipe()
        (self.root/'recipe.json').write_text('{}')
        with patch.object(self.resolver, 'member') as member:
            with self.assertRaisesRegex(core.InstallError, 'kontrollsum'):
                self.resolver.resolve(metadata)
            member.assert_not_called()

    def test_wrong_font_runtime_is_rejected_before_loading_assets(self):
        unity = SimpleNamespace(__version__='unexpected')
        lz4 = SimpleNamespace(__version__='4.4.5', library_version_string=lambda: '1.9.4')
        with patch('payloads.importlib.import_module', side_effect=[unity, lz4]):
            with self.assertRaisesRegex(ValueError, 'låste bibliotekversjonene'):
                payloads.migrate_font(b'unused', {'unitypy': '1.25.4', 'lz4': '4.4.5', 'lz4_library': '1.9.4'})


if __name__ == '__main__':
    unittest.main()
