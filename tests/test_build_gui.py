"""Packaging options must not change the existing BepInEx release layout."""
from pathlib import Path
import importlib.util
import io
import sys
import tarfile
import tempfile
import unittest
import zipfile
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('shared_build_tests', ROOT/'__init__.py',
                                            submodule_search_locations=[str(ROOT)])
package = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = package
spec.loader.exec_module(package)
from shared_build_tests import build_gui


class PackagingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.root = self.base/'game/installer'
        self.shared = self.base/'shared'
        self.app = self.base/'app'
        self.out = self.base/'dist'
        for path in (self.root/'inputs', self.shared, self.app/'licenses', self.out):
            path.mkdir(parents=True)
        (self.shared/'LICENSE').write_text('Installer GPLv3 license')
        (self.shared/'app.py').write_text('# released installer source')
        (self.root/'package.py').write_text('# game build adapter')
        (self.root.parent/'translation.txt').write_text('translation source')
        with tarfile.open(self.root/'inputs/qt-source.tar.gz','w:gz') as archive:
            text=b'Qt library license'
            entry=tarfile.TarInfo('qt/LICENSE');entry.size=len(text)
            archive.addfile(entry,io.BytesIO(text))

    def source_archive(self, options):
        with patch.object(build_gui,'SHARED',self.shared), patch.object(build_gui,'fetch',return_value=[{'name':'qt-source.tar.gz'}]):
            build_gui.gui_notices(self.root,'1.0','game',('translation.txt',),self.app,self.out,options)
        return next(self.out.glob('*.zip'))

    def test_existing_source_distribution_is_unchanged_by_default(self):
        options=build_gui.build_options({})
        self.assertEqual(options['required_dependency_licenses'],['BepInEx-MIT.txt','Doorstop-LGPL-2.1.txt'])
        archive=self.source_archive({})
        self.assertEqual(archive.name,'game-v1.0-gui-kilder.zip')
        with zipfile.ZipFile(archive) as z:
            self.assertIn('qt-source.tar.gz',z.namelist())
            self.assertIn('installer/shared/app.py',z.namelist())
            self.assertIn('installer/package.py',z.namelist())
            self.assertIn('translation.txt',z.namelist())

    def test_libraries_only_archive_excludes_installer_and_game_sources(self):
        url='https://github.com/example/shared/tree/0123456789'
        archive=self.source_archive({'source_distribution':'libraries-only','installer_source_url':url,
                                     'required_dependency_licenses':[]})
        self.assertEqual(archive.name,'game-v1.0-bibliotek-kilder.zip')
        with zipfile.ZipFile(archive) as z:
            self.assertEqual(set(z.namelist()),{'qt-source.tar.gz','LES-MEG.txt'})
            self.assertIn(url,z.read('LES-MEG.txt').decode())
        self.assertIn(url,(self.app/'licenses/Installer-SOURCE.txt').read_text())
        self.assertTrue((self.app/'licenses/Qt-sources/qt/LICENSE').is_file())

    def test_legacy_adapter_license_name_is_replaced_in_both_locations(self):
        for folder in (self.app/'licenses', self.app/'_internal/bundle/licenses'):
            folder.mkdir(parents=True, exist_ok=True)
            (folder/'Installer-MIT.txt').write_text('old adapter filename')
        self.source_archive({})
        for folder in (self.app/'licenses', self.app/'_internal/bundle/licenses'):
            self.assertFalse((folder/'Installer-MIT.txt').exists())
            self.assertEqual((folder/'Installer-GPL-3.0.txt').read_text(), 'Installer GPLv3 license')

    def test_invalid_source_and_package_options_fail(self):
        for manifest in ({'source_distribution':'libraries-only'},
                         {'source_distribution':'unknown'},
                         {'python_packages':['UnityPy; bad']},
                         {'python_excludes':['bad/name']},
                         {'required_dependency_licenses':['../LICENSE']}):
            with self.subTest(manifest=manifest), self.assertRaises(ValueError):
                build_gui.build_options(manifest)

    def test_dependency_licenses_follow_active_extras_without_cycles(self):
        distributions={
            'Root':SimpleNamespace(metadata={'Name':'Root'},requires=['Child[images]','Ignored; python_version < "2"']),
            'Child':SimpleNamespace(metadata={'Name':'Child'},requires=['Leaf; extra == "images"','Root']),
            'Leaf':SimpleNamespace(metadata={'Name':'Leaf'},requires=[])
        }
        with patch.object(build_gui.importlib.metadata,'packages_distributions',return_value={'root':['Root']}), \
             patch.object(build_gui.importlib.metadata,'distribution',side_effect=distributions.__getitem__):
            found=build_gui.package_distributions(['root'])
        self.assertEqual([d.metadata['Name'] for d in found],['Child','Leaf','Root'])

    def test_optional_package_requires_full_license(self):
        dist=SimpleNamespace(metadata={'Name':'Example','License':'MIT'},version='1.0',files=[])
        with self.assertRaisesRegex(ValueError,'Mangler full lisenstekst'):
            build_gui.copy_package_licenses(dist,self.app,required=True)
        dist.metadata['License']='MIT license\n'+('Complete license terms and copyright.\n'*8)
        build_gui.copy_package_licenses(dist,self.app,required=True)
        self.assertEqual((self.app/'licenses/Example/LICENSE.txt').read_text(),dist.metadata['License'])


if __name__=='__main__':
    unittest.main()
