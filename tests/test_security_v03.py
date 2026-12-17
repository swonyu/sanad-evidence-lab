"""Fifteen scoped v0.3 security/contract reviews; not fifteen full-system audits."""
import contextlib
import copy
import io
import json
import os
import re
import select
import socket
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from sanad.engine import EvidenceEngine, model_status, select_quote
from sanad.retrieval import ROOT, EvidenceIndex
from scripts import package_release


class SecurityV03Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpus = json.loads((ROOT / 'data' / 'corpus.json').read_text())
        cls.document = EvidenceIndex().documents[0]

    def discovery(self, models):
        def local(path, *args, **kwargs):
            return {'models': models} if path == '/api/tags' else {'details': {'format': 'gguf'}}
        with patch.dict(os.environ, {'SANAD_OLLAMA_MODEL': ''}), patch('sanad.engine.local_json', side_effect=local):
            return model_status()

    def model(self, **changes):
        return {'name': 'review-local', 'size': 4_000_000, 'details': {'format': 'gguf'}, **changes}

    def selection(self, answer, **outer):
        response = {'response': json.dumps(answer), **outer}
        with patch('sanad.engine.local_json', return_value=response):
            return select_quote('lost device', [self.document], 'review-local')

    def load_modified(self, mutate):
        corpus = copy.deepcopy(self.corpus)
        mutate(corpus)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'corpus.json'
            path.write_text(json.dumps(corpus))
            return EvidenceIndex(path)

    def prepare_package(self, root):
        (root / 'README.md').write_text('Synthetic source fixture only.')
        (root / 'run.command').write_text('echo local fixture\n')
        return root / 'release.zip'

    def test_s01_model_identifier_ambiguity(self):
        self.assertTrue(self.discovery([self.model()])['available'])
        for models in [[self.model(), self.model()], [self.model(name='bad\nidentifier')]]:
            with self.subTest(models=models):
                self.assertFalse(self.discovery(models)['available'])

    def test_s02_model_capacity_metadata_is_bounded(self):
        for size in [float('inf'), float('nan'), -1, True, '4000000', 10 ** 400]:
            with self.subTest(size_type=type(size).__name__):
                self.assertFalse(self.discovery([self.model(size=size)])['available'])

    def test_s03_duplicate_model_json_decisions_fail_closed(self):
        value = '{"supported":false,"supported":true,"document_id":"' + self.document['id'] + '"}'
        with patch('sanad.engine.local_json', return_value={'response': value}), self.assertRaises(ValueError):
            select_quote('lost device', [self.document], 'review-local')

    def test_s04_support_schema_cannot_contradict_itself(self):
        for answer in [
            {'supported': False, 'document_id': self.document['id']},
            {'supported': True, 'document_id': self.document['id'], 'answer': 'Untrusted extra prose'},
        ]:
            with self.subTest(answer=answer), self.assertRaises(ValueError):
                self.selection(answer)

    def test_s05_provider_completion_identity_and_error_contract(self):
        answer = {'supported': True, 'document_id': self.document['id']}
        self.assertEqual(self.selection(answer, done=True, model='review-local')[0], self.document['text_en'])
        for outer in [{'done': False}, {'model': 'different-model'}, {'done': True, 'error': 'provider failure'}]:
            with self.subTest(outer=outer), self.assertRaises(ValueError):
                self.selection(answer, **outer)

    def test_s06_direct_engine_generation_requires_boolean(self):
        with patch('sanad.engine.model_status', return_value={'available': False, 'model': None}):
            for value in ['true', 1, [], None]:
                with self.subTest(value=value), self.assertRaises(ValueError):
                    EvidenceEngine().query('lost device', generate=value)

    def test_s07_loaded_source_snapshot_is_not_publicly_mutable(self):
        index = EvidenceIndex()
        document = index.documents[0]
        original = document['text_en']
        try:
            document['text_en'] = 'An uncited post-load replacement.'
        except TypeError:
            pass
        result = EvidenceEngine(index).query('lost device')
        self.assertEqual(result['answer'], original)
        self.assertIn(result['answer'], result['citations'][0]['text'])
        self.assertTrue(index.verify_citation(document['id'], document['version'], document['source_sha256'])['verified'])
        for field, fragment in [('text_en', 'share passwords in the report.'), ('text_ar', 'تشارك كلمات المرور في البلاغ.')]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.load_modified(lambda c, key=field, text=fragment: c['documents'][0].update({key: text}))

    def test_s08_loaded_versions_fit_verification_api(self):
        index = self.load_modified(lambda c: c['documents'][0].update(version='v' * 100))
        document = index.documents[0]
        self.assertTrue(index.verify_citation(document['id'], document['version'], document['source_sha256'])['verified'])
        with self.assertRaises(ValueError):
            self.load_modified(lambda c: c['documents'][0].update(version='v' * 101))

    def test_s09_nonbody_source_fields_have_budgets(self):
        for field, bound in [('title', 500), ('title_ar', 500), ('section', 200), ('language', 50)]:
            def oversized(corpus, key=field, size=bound):
                document = corpus['documents'][0]
                document[key] = 'x' * (size + 1)
                document['text'] = (f"{document['title']}\n{document['text_en']}\n\n"
                                    f"{document['title_ar']}\n{document['text_ar']}")
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.load_modified(oversized)
        with self.assertRaises(ValueError):
            self.load_modified(lambda c: c.update(name='x' * 201))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'large-corpus.json'
            raw = json.dumps(self.corpus).encode()
            path.write_bytes(raw + b' ' * (2_000_001 - len(raw)))
            with self.assertRaises(ValueError):
                EvidenceIndex(path)

    def test_s10_unknown_source_metadata_is_not_publicly_exposed(self):
        try:
            index = self.load_modified(lambda c: c['documents'][0].update(private_note='Synthetic private marker'))
        except ValueError:
            return
        self.assertNotIn('private_note', index.documents[0])

    def test_s11_archive_failure_preserves_prior_release(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            output = self.prepare_package(root)
            output.write_bytes(b'previous complete archive')
            original = zipfile.ZipFile.writestr
            calls = 0

            def fail_after_first(archive, *args, **kwargs):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise OSError('simulated write failure')
                return original(archive, *args, **kwargs)

            with patch.object(package_release, 'ROOT', root), patch.object(zipfile.ZipFile, 'writestr', fail_after_first), contextlib.redirect_stdout(io.StringIO()), self.assertRaises(OSError):
                package_release.package(output)
            self.assertEqual(output.read_bytes(), b'previous complete archive')
            self.assertEqual({p.name for p in root.iterdir()}, {'README.md', 'run.command', 'release.zip'})

    def test_s12_archive_output_cannot_replace_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.prepare_package(root)
            before = (root / 'README.md').read_bytes()
            with patch.object(package_release, 'ROOT', root), contextlib.redirect_stdout(io.StringIO()), self.assertRaises(ValueError):
                package_release.package(root / 'README.md')
            self.assertEqual((root / 'README.md').read_bytes(), before)

    def test_s13_archive_destination_symlink_cannot_retarget_write(self):
        with tempfile.TemporaryDirectory() as folder:
            parent = Path(folder)
            root = parent / 'source'
            root.mkdir()
            output = self.prepare_package(root)
            external = parent / 'unrelated.zip'
            external.write_bytes(b'unrelated target')
            output.symlink_to(external)
            with patch.object(package_release, 'ROOT', root), contextlib.redirect_stdout(io.StringIO()), self.assertRaises((ValueError, OSError)):
                package_release.package(output)
            self.assertEqual(external.read_bytes(), b'unrelated target')

    def test_s14_selected_source_symlink_swap_cannot_leak_outside_root(self):
        for variant in ['leaf', 'ancestor']:
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as folder:
                parent = Path(folder)
                root = parent / 'source'
                root.mkdir()
                output = self.prepare_package(root)
                external = parent / 'outside'
                external.mkdir()
                marker = b'SYNTHETIC OUTSIDE-ROOT PRIVACY MARKER'
                (external / 'README.md').write_bytes(marker)
                (external / 'ARCHITECTURE.md').write_bytes(marker)
                (root / 'docs').mkdir()
                (root / 'docs' / 'ARCHITECTURE.md').write_text('Synthetic design fixture')
                original = package_release.selected_files

                def switched(original=original, variant=variant, external=external, root=root):
                    for path, relative in original():
                        if variant == 'leaf' and relative == Path('README.md'):
                            path.unlink()
                            path.symlink_to(external / 'README.md')
                        elif variant == 'ancestor' and relative == Path('docs/ARCHITECTURE.md'):
                            (root / 'docs').rename(root / 'previous-docs')
                            (root / 'docs').symlink_to(external, target_is_directory=True)
                        yield path, relative

                with patch.object(package_release, 'ROOT', root), patch.object(package_release, 'selected_files', switched), contextlib.redirect_stdout(io.StringIO()):
                    try:
                        package_release.package(output)
                    except (ValueError, OSError):
                        pass
                if output.exists():
                    with zipfile.ZipFile(output) as archive:
                        for name in archive.namelist():
                            self.assertNotIn(marker, archive.read(name))
        # A nonregular-file swap must not block before the regular-file check.
        with tempfile.TemporaryDirectory() as folder:
            os.mkfifo(Path(folder) / 'README.md')
            program = ('from pathlib import Path; from scripts import package_release as p; '
                       f'p.ROOT=Path({folder!r}); p.read_source(Path("README.md"))')
            result = subprocess.run([sys.executable, '-c', program], cwd=ROOT,
                                    env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONPATH': str(ROOT)},
                                    capture_output=True, text=True, timeout=2)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('regular files', result.stderr)

    def test_s15_ephemeral_cli_port_reports_actual_listener(self):
        environment = {**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONPATH': str(ROOT)}
        process = subprocess.Popen([sys.executable, '-m', 'sanad.server', '--port', '0'], cwd=ROOT,
                                   env=environment, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            ready, _, _ = select.select([process.stdout], [], [], 5)
            self.assertTrue(ready, 'Isolated server did not print its listener within five seconds')
            line = process.stdout.readline()
            match = re.search(r'http://127\.0\.0\.1:(\d+)', line)
            self.assertIsNotNone(match, line)
            self.assertTrue(1 <= int(match[1]) <= 65535, line)
        finally:
            process.terminate()
            process.communicate(timeout=5)
        for port in ['-1', '65536']:
            result = subprocess.run([sys.executable, '-m', 'sanad.server', '--port', port], cwd=ROOT,
                                    env=environment, capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn('Traceback', result.stderr)
        with socket.socket() as occupied:
            occupied.bind(('127.0.0.1', 0))
            occupied.listen(1)
            port = str(occupied.getsockname()[1])
            result = subprocess.run([sys.executable, '-m', 'sanad.server', '--port', port], cwd=ROOT,
                                    env=environment, capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 2)
            self.assertIn('Try another --port', result.stderr)
            self.assertNotIn('Traceback', result.stderr)


if __name__ == '__main__':
    unittest.main()
