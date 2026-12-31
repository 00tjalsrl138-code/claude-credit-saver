#!/usr/bin/env python3
"""claude-credit-saver / harden_scheduled_tasks.py  (Windows Task Scheduler)

Finds scheduled tasks that run `claude -p ...` and, with --apply,
  1. turns off "run missed task as soon as possible" (StartWhenAvailable), so that a reboot does not fire every
     missed job at once (this is what burns a 5-hour window right after you switch the PC on);
  2. appends `--max-budget-usd N` as a per-run safety cap (a client-side estimate, NOT your subscription limit).
Dry run by default. A JSON backup of the old settings is written before any change.
"""
import sys, json, subprocess, argparse, os, datetime
sys.stdout.reconfigure(encoding='utf-8')
ap = argparse.ArgumentParser()
ap.add_argument('--apply', action='store_true')
ap.add_argument('--budget', type=float, default=12.0, help='per-run cap in USD (default 12)')
ap.add_argument('--keep-catchup', action='store_true', help='do not touch StartWhenAvailable')
a = ap.parse_args()
if os.name != 'nt':
    sys.exit('Windows only. On Linux/macOS use cron (it does not catch up missed runs) and add --max-budget-usd to your `claude -p` commands.')


def ps(cmd):
    cmd = '[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; ' + cmd      # non-English Windows consoles default to a legacy code page
    r = subprocess.run(['powershell', '-NoProfile', '-Command', cmd], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode:
        sys.exit(r.stderr.strip() or 'PowerShell failed')
    return (r.stdout or '').strip()


LIST = ("Get-ScheduledTask | ForEach-Object { $x=$_.Actions | Select-Object -First 1; "
        "[pscustomobject]@{Path=$_.TaskPath;Name=$_.TaskName;Exec=$x.Execute;Args=$x.Arguments;Catch=[bool]$_.Settings.StartWhenAvailable} } | ConvertTo-Json -Compress")
out = ps(LIST)
tasks = json.loads(out) if out else []
tasks = tasks if isinstance(tasks, list) else [tasks]
hits = [t for t in tasks if t.get('Exec') and 'claude' in t['Exec'].lower() and ' -p' in (' ' + (t.get('Args') or ''))]
print('scheduled tasks running `claude -p`: %d' % len(hits))
for t in hits:
    print('  %-34s catch-up=%s budget-flag=%s\n    %s %s' % (t['Path'] + t['Name'], t['Catch'], 'max-budget-usd' in (t['Args'] or ''), t['Exec'], t['Args']))
if not a.apply:
    print('\n(dry run) re-run with --apply to change them. A backup is written first.')
    sys.exit()

if not hits:
    sys.exit()
bk = os.path.expanduser('~/.claude/credit-saver-backup-%s.json' % datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
os.makedirs(os.path.dirname(bk), exist_ok=True)
with open(bk, 'x', encoding='utf-8') as backup:
    json.dump(hits, backup, indent=1, ensure_ascii=False)
print('backup written:', bk)
for t in hits:
    changes = []
    if t['Catch'] and not a.keep_catchup:
        changes.append("$task.Settings.StartWhenAvailable=$false")
    if 'max-budget-usd' not in (t.get('Args') or ''):
        changes.append("$task.Actions[0].Arguments += ' --max-budget-usd %g'" % a.budget)
    if changes:
        # Match literally, including names with wildcard characters.
        path, name = (t[key].replace("'", "''") for key in ('Path', 'Name'))
        ps("$ErrorActionPreference='Stop'; "
           f"$matchesFound=@(Get-ScheduledTask | Where-Object {{ $_.TaskPath -eq '{path}' -and $_.TaskName -eq '{name}' }}); "
           "if ($matchesFound.Count -ne 1) { throw 'Expected exactly one scheduled task' }; "
           "$task=$matchesFound[0]; "
           + '; '.join(changes) + "; Set-ScheduledTask -InputObject $task | Out-Null")
        print('updated:', t['Path'] + t['Name'])
