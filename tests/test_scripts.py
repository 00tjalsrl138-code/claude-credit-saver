import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'


def run(script, *args):
    return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                          capture_output=True, text=True, encoding='utf-8')


class AnalyzerTests(unittest.TestCase):
    def test_invalid_records_duplicate_snapshots_and_zero_session(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / 'project'
            project.mkdir()
            def record(mid, t, output):
                return json.dumps({'timestamp': t, 'message': {'id': mid,
                    'usage': {'output_tokens': output}}})
            (project / 'a.jsonl').write_text('\n'.join([
                'null', '{broken', record('id', 'bad', 2),
                record('id', '2026-01-01T01:00:00Z', 10),
                record('id', '2026-01-01T02:00:00Z', 200000)]), encoding='utf-8')
            (project / 'b.jsonl').write_text(record('id', '2026-01-01T01:00:00Z', 10),
                                            encoding='utf-8')
            (project / 'c.jsonl').write_text(record('zero', '2026-01-01T01:00:00', 0),
                                            encoding='utf-8')
            result = run('analyze.py', '--projects-dir', temp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('calls: 2 | sessions: 2', result.stdout)
            self.assertIn('total weighted units: 1.0M', result.stdout)
            self.assertIn('output          100.0%', result.stdout)
            self.assertIn('a fresh session per task (UPPER bound, assumes a baseline context): no change in units', result.stdout)
            self.assertIn('skipped 3', result.stderr)
            self.assertNotIn('Traceback', result.stderr)

    def test_zero_usage(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / 'project'
            project.mkdir()
            (project / 'a.jsonl').write_text(json.dumps({'timestamp': '2026-01-01T00:00:00Z',
                'message': {'usage': {'input_tokens': 0}}}), encoding='utf-8')
            result = run('analyze.py', '--projects-dir', temp)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('no nonzero usage', result.stderr)

    def test_invalid_options(self):
        for args in [('--hours', 'nan'), ('--cap', '0'), ('--wcc', '-1')]:
            self.assertEqual(run('analyze.py', *args).returncode, 2)


class SettingsTests(unittest.TestCase):
    def test_create_backup_preserve_and_idempotence(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / 'nested' / 'settings.json'
            args = ('--settings-file', p)
            self.assertEqual(run('apply_settings.py', *args).returncode, 0)
            self.assertFalse(p.exists())
            self.assertEqual(run('apply_settings.py', *args, '--apply').returncode, 0)
            self.assertEqual(json.loads(p.read_text()), {'autoCompactWindow': 200000})
            original = b'{"other": true, "autoCompactWindow": 200000}'
            p.write_bytes(original)
            result = run('apply_settings.py', *args, '--apply', '--window', '100000')
            self.assertEqual(result.returncode, 0, result.stderr)
            backup, = p.parent.glob('*.bak_credit_saver-*')
            self.assertEqual(backup.read_bytes(), original)
            self.assertEqual(json.loads(p.read_text()), {'other': True, 'autoCompactWindow': 100000})
            self.assertEqual(run('apply_settings.py', *args, '--apply', '--window', '100000').returncode, 0)
            self.assertEqual(len(list(p.parent.glob('*.bak_credit_saver-*'))), 1)

    def test_invalid_settings_untouched(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / 'settings.json'
            for content in ('{broken', '[]'):
                p.write_text(content)
                result = run('apply_settings.py', '--settings-file', p, '--apply')
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(p.read_text(), content)
                self.assertEqual(list(p.parent.glob('*.bak_credit_saver-*')), [])


class AuditTests(unittest.TestCase):
    def test_duplicate_paths_and_invalid_ratio(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / 'CLAUDE.md'
            p.write_text('1234567890', encoding='utf-8')
            result = run('audit_context_files.py', '--tokens-per-char', '1', p, p)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('Estimated total: 10 tokens', result.stdout)
            self.assertEqual(run('audit_context_files.py', '--tokens-per-char', 'nan', p).returncode, 2)
