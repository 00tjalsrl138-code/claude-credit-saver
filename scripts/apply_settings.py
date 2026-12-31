#!/usr/bin/env python3
"""Set autoCompactWindow locally. Dry run by default; keep a unique backup."""
import argparse
import datetime
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

sys.stdout.reconfigure(encoding='utf-8')
ap = argparse.ArgumentParser()
ap.add_argument('--apply', action='store_true')
ap.add_argument('--window', type=int, default=200000)
ap.add_argument('--settings-file', type=Path, default=Path.home() / '.claude/settings.json')
a = ap.parse_args()
if a.window <= 0:
    ap.error('--window must be positive')

p = a.settings_file.expanduser().resolve()
temp = None
try:
    original = p.read_bytes() if p.exists() else None
    s = json.loads(original) if original is not None else {}
    if not isinstance(s, dict):
        raise ValueError('settings must contain a JSON object')
    print('current autoCompactWindow:', s.get('autoCompactWindow'), '-> new:', a.window)
    if not a.apply:
        print('(dry run) add --apply')
    elif s.get('autoCompactWindow') == a.window:
        print('already set')
    else:
        p.parent.mkdir(parents=True, exist_ok=True)
        if original is not None:
            stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
            backup = p.with_name(p.name + '.bak_credit_saver-' + stamp)
            with backup.open('xb') as f:
                f.write(original)
            print('backup:', backup)
        s['autoCompactWindow'] = a.window
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=p.parent,
                                         prefix=p.name + '.', delete=False) as f:
            temp = Path(f.name)
            json.dump(s, f, indent=2, ensure_ascii=False)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        if original is not None:
            shutil.copymode(p, temp)
        current = p.read_bytes() if p.exists() else None
        if current != original:
            raise RuntimeError('settings changed during update; retry after reviewing them')
        os.replace(temp, p)
        print('written:', p)
except (OSError, ValueError, RuntimeError) as exc:
    sys.exit(f'could not update settings: {exc}')
finally:
    if temp is not None:
        temp.unlink(missing_ok=True)
