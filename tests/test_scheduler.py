"""Exercise the Windows CLI with in-memory replacements for scheduler cmdlets."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'harden_scheduled_tasks.py'
MOCK = r"""
function Get-ScheduledTask {
    foreach ($path in '\other\', '\team\') {
        [pscustomobject]@{
            TaskName="job's [1]"; TaskPath=$path
            Settings=[pscustomobject]@{StartWhenAvailable=$true}
            Actions=@(
                [pscustomobject]@{Execute='claude.exe'; Arguments='-p hello'}
                [pscustomobject]@{Execute='cleanup.exe'; Arguments='finish'}
            )
        }
    }
}
function Set-ScheduledTask($InputObject) {
    if ($env:FAIL_SAVE) { throw 'save failed' }
    $InputObject | ConvertTo-Json -Depth 5 -Compress | Add-Content $env:RESULT -Encoding UTF8
}
"""


@unittest.skipUnless(os.name == 'nt', 'requires Windows PowerShell')
class SchedulerTests(unittest.TestCase):
    def invoke(self, *args, fail=False):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        result = self.home / 'result.jsonl'
        # Only the child process intercepts the script's PowerShell calls.
        wrapper = """
import os, runpy, subprocess, sys
run = subprocess.run
def fake(command, **kwargs):
    assert command[:3] == ['powershell', '-NoProfile', '-Command']
    command[-1] = os.environ['MOCK_PS'] + command[-1]
    return run(command, **kwargs)
subprocess.run = fake
sys.argv.pop(0)
runpy.run_path(sys.argv[0], run_name='__main__')
"""
        proc = subprocess.run(
            [sys.executable, '-c', wrapper, str(SCRIPT), *args],
            env=dict(os.environ, USERPROFILE=str(self.home), RESULT=str(result),
                     MOCK_PS=MOCK, FAIL_SAVE='1' if fail else ''),
            capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.saved = ([json.loads(line) for line in result.read_text(encoding='utf-8-sig').splitlines()]
                      if result.exists() else [])
        return proc

    def test_apply_preserves_actions_and_distinguishes_folders(self):
        proc = self.invoke('--apply')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        backup, = (self.home / '.claude').glob('*.json')
        original = json.loads(backup.read_text(encoding='utf-8'))
        paths = ['\\other\\', '\\team\\']
        self.assertEqual([row['Path'] for row in original], paths)
        self.assertEqual([row['TaskPath'] for row in self.saved], paths)
        for task in self.saved:
            first, second = task['Actions']
            self.assertEqual(first['Arguments'], '-p hello --max-budget-usd 12')
            self.assertEqual(second, {'Execute': 'cleanup.exe', 'Arguments': 'finish'})
            self.assertFalse(task['Settings']['StartWhenAvailable'])

    def test_dry_run(self):
        proc = self.invoke()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("\\team\\job's [1]", proc.stdout)
        self.assertFalse(self.saved)
        self.assertFalse((self.home / '.claude').exists())

    def test_failed_write(self):
        proc = self.invoke('--apply', fail=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('save failed', proc.stderr)
        self.assertNotIn('updated:', proc.stdout)
