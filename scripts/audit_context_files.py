#!/usr/bin/env python3
"""Estimate context-file sizes locally; project memory indexes are counted separately."""
import argparse
import glob
import math
import os
from pathlib import Path
import re
import sys

sys.stdout.reconfigure(encoding='utf-8')
ap = argparse.ArgumentParser()
ap.add_argument('paths', nargs='*')
ap.add_argument('--tokens-per-char', type=float, default=0.7,
                help='0.25 for English, ~0.6-0.9 for Korean/Japanese mixed markdown')
a = ap.parse_args()
if not math.isfinite(a.tokens_per_char) or a.tokens_per_char <= 0:
    ap.error('--tokens-per-char must be finite and positive')

def measure(paths):
    total = 0
    seen = set()
    for name in paths:
        p = Path(name).expanduser().resolve()
        if p in seen or not p.is_file():
            continue
        seen.add(p)
        try:
            content = p.read_text(encoding='utf-8', errors='replace')
        except OSError as exc:
            print(f'warning: {p}: {exc}', file=sys.stderr)
            continue
        total += len(content)
        print(f'\n{p}: {len(content)} chars ~ {len(content) * a.tokens_per_char:,.0f} tokens')
        for section in sorted(re.split(r'(?m)^(?=## )', content), key=len, reverse=True)[:5]:
            print('   %6d chars  %s' % (len(section), section.split('\n', 1)[0][:70]))
    print(f'\nEstimated total: {total * a.tokens_per_char:,.0f} tokens')
    if total * a.tokens_per_char > 10000:
        print(f'Approximate reduction to reach 10k: {total * a.tokens_per_char - 10000:,.0f} tokens')
    return total

if a.paths:
    measure(a.paths)
else:
    measure(['CLAUDE.md', os.path.expanduser('~/.claude/CLAUDE.md')])
    print('Current directory + user instructions estimate')
    for path in sorted(glob.glob(os.path.expanduser('~/.claude/projects/*/memory/MEMORY.md'))):
        measure([path])
        print('Project memory index (separate estimate)')
    print('\nReview the files relevant to your active project against the ~10k-token guideline.')
    print('Other projects may load different instructions; actual context depends on Claude Code configuration.')
