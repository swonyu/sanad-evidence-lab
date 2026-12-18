import contextlib
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from scripts import package_release


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def write(self, name, text):
        path = self.root/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(text)
        return path

    def test_release_has_only_allowlisted_sources(self):
        included = {'.github/workflows/verify.yml','README.md','sanad/app.py','docs/ARCHITECTURE.md','docs/sanad.png',
                    'docs/workbench.png','artifacts/experiments.json',
                    'data/selector_judgments.json','data/detail_checks.tsv','data/detail_regression.tsv','data/detail_depth.tsv','data/detail_context.tsv','data/detail_followup.tsv','data/detail_transfer.tsv',
                    'sanad/quantities.py', 'tests/test_policy_transfer.py',
                    'data/museum/corpus.json', 'data/museum/questions.tsv',
                    'data/radio/corpus.json', 'data/radio/questions.tsv',
                    'data/observatory/book.json', 'data/observatory/cases.json', 'tests/test_observatory.py',
                    'data/theatre/book.json', 'data/theatre/cases.json', 'tests/test_theatre.py',
                    'data/detail_scenarios.tsv','tests/test_scenarios.py','docs/DETAIL_CHECKS.md','docs/SELECTOR_REVIEW.md','docs/FINE_UI_REVIEW_V04.md',
                    'scripts/browser_review.mjs','tests/browser/fine_contracts.mjs',
                    'tests/browser/regression_v03.mjs','artifacts/ui-v04-qa.json',
                    'artifacts/selector-v04-public/plan.json',
                    'artifacts/selector-v04-public/report.json'}
        for name in included:
            self.write(name,'safe')
        for name in ['.env','sanad/.env','docs/.DS_Store','docs/unreviewed.png','docs/secret.pem','sanad/.private/key.json','.venv/bin/private.py','artifacts/sanad-independent-review.md','artifacts/screenshot.png','docs/private-notes.md','artifacts/.private/evaluation.json','artifacts/other/evaluation.json','data/private.json','data/museum/private.json','data/observatory/private.json','data/observatory/corpus.json','data/theatre/private.json','data/theatre/corpus.json','data/radio/cases.json','data/private/questions.tsv','tests/notes.md','scripts/private.json','sanad/private.md','sanad/static/private.json','tests/browser/private.mjs','tests/browser/notes.md','artifacts/selector-v04-whole-pipeline/events.jsonl','artifacts/selector-v04-whole-pipeline/plan.json','artifacts/selector-v04-whole-pipeline/report.json','artifacts/review-private/selector-judgments-pre-export.json','artifacts/selector-v04-other/report.json']:
            self.write(name,'private')
        (self.root/'docs'/'link.md').symlink_to(self.root/'README.md')
        with patch.object(package_release,'ROOT',self.root):
            names = {str(relative) for _,relative in package_release.selected_files()}
        self.assertEqual(names,included)

    def test_manifest_matches_every_file_and_contains_no_local_path(self):
        self.write('README.md','Evidence, not promises.')
        self.write('sanad/example.py','print("hello")\n')
        output = self.root/'release.zip'
        with patch.object(package_release,'ROOT',self.root), contextlib.redirect_stdout(io.StringIO()):
            package_release.package(output)
        with zipfile.ZipFile(output) as archive:
            manifest = json.loads(archive.read('sanad-evidence-lab/RELEASE_MANIFEST.json'))
            self.assertEqual(len(archive.namelist()),len(manifest['files'])+1)
            for item in manifest['files']:
                content = archive.read('sanad-evidence-lab/'+item['path'])
                self.assertEqual(item['bytes'],len(content))
                self.assertEqual(item['sha256'],hashlib.sha256(content).hexdigest())
            self.assertNotIn(str(self.root),json.dumps(manifest))

    def test_credential_pattern_refuses_before_overwriting_archive(self):
        self.write('docs/ARCHITECTURE.md','sk'+'-'+'A'*30)
        output = self.write('release.zip','existing')
        with patch.object(package_release,'ROOT',self.root), self.assertRaisesRegex(ValueError,'Potential credential'):
            package_release.package(output)
        self.assertEqual(output.read_text(),'existing')

    def test_launcher_executable_bit_is_preserved_in_zip(self):
        launcher = self.write('run.command','#!/bin/sh\necho demo\n')
        launcher.chmod(0o755)
        output = self.root/'release.zip'
        with patch.object(package_release,'ROOT',self.root), contextlib.redirect_stdout(io.StringIO()):
            package_release.package(output)
        with zipfile.ZipFile(output) as archive:
            info = archive.getinfo('sanad-evidence-lab/run.command')
            self.assertEqual((info.external_attr >> 16) & 0o777,0o755)

    def test_release_version_matches_package_metadata(self):
        import tomllib

        import sanad
        root = Path(__file__).resolve().parent.parent
        self.assertEqual(tomllib.loads((root/'pyproject.toml').read_text())['project']['version'],sanad.__version__)


if __name__ == '__main__':
    unittest.main()
