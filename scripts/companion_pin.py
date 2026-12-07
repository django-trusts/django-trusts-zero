#!/usr/bin/env python3
"""The companion django-trusts pin has one home: requirements.txt.

That file's ``django-trusts.git@<40 hex>`` line is the only copy.
CI checks the revision out by running this script. ``DEV.md``, the
workflow, and ``scripts/verify-kernel-checkout.py`` must not repeat a
SHA. Those copies drifted: at 1ebb5c2 ``DEV.md`` still said
``cbe72e573911`` while ``requirements.txt`` had moved to ``f89812398756``,
and ``5e331d0`` existed only to recopy the SHA.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

PIN_LINE = re.compile(
    r'^django-trusts @ git\+https://github\.com/django-trusts/'
    r'django-trusts\.git@([0-9a-f]{40})\s*$',
    re.M,
)
SHA = re.compile(r'[0-9a-f]{40}')

# Pin surfaces. A 40-hex SHA here is a second copy even when it is not
# the current requirements.txt pin (that is how DEV.md drifted).
PIN_SURFACES = (
    'DEV.md',
    '.github/workflows/ci.yml',
    '.github/workflows/follow-core-dev.yml',
    'scripts/verify-kernel-checkout.py',
)

SKIP_DIRS = {
    '.git',
    '.deps',
    'dist',
    '__pycache__',
    '.venv',
    'docs/_build',
}


def read_companion_sha(root: Path | None = None) -> str:
    """Return the only companion SHA, from requirements.txt."""
    root = ROOT if root is None else Path(root)
    text = (root / 'requirements.txt').read_text(encoding='utf-8')
    found = PIN_LINE.findall(text)
    if len(found) != 1:
        raise SystemExit(
            'requirements.txt must contain exactly one line '
            "'django-trusts @ git+https://github.com/django-trusts/"
            "django-trusts.git@<40 hex>'. That line is the only companion "
            'pin. Found %d.' % len(found)
        )
    return found[0]


def check_companion_pin(root: Path | None = None) -> list[str]:
    """Return errors naming the file to edit. Empty means the pin is single."""
    root = ROOT if root is None else Path(root)
    errors = []
    live = read_companion_sha(root)
    for rel in PIN_SURFACES:
        path = root / rel
        if not path.is_file():
            errors.append(
                '%s is missing. Do not hardcode a companion SHA; '
                'read requirements.txt via scripts/companion_pin.py.' % rel
            )
            continue
        shas = SHA.findall(path.read_text(encoding='utf-8'))
        if shas:
            errors.append(
                '%s hardcodes companion SHA %s. Delete it. The only pin is '
                'the django-trusts.git@ line in requirements.txt (%s). '
                'CI must run scripts/companion_pin.py and check that ref out.'
                % (rel, shas[0], live)
            )
    for path in _text_files(root):
        rel = path.relative_to(root).as_posix()
        if rel == 'requirements.txt' or rel in PIN_SURFACES:
            continue
        text = path.read_text(encoding='utf-8', errors='replace')
        if live in text:
            errors.append(
                '%s copies the live companion pin %s. Delete the copy. '
                'Read it from requirements.txt via scripts/companion_pin.py.'
                % (rel, live)
            )
    return errors


def _text_files(root: Path):
    for path in root.rglob('*'):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.suffix.lower() not in {
            '.py', '.md', '.rst', '.yml', '.yaml', '.txt', '.toml', '.cfg',
        }:
            continue
        yield path


def main(argv: list[str]) -> int:
    root = ROOT
    check_only = False
    args = argv[1:]
    if '--root' in args:
        root = Path(args[args.index('--root') + 1])
    if '--check' in args:
        check_only = True
    errors = check_companion_pin(root)
    if errors:
        sys.stderr.write('\n'.join(errors) + '\n')
        return 1
    if not check_only:
        print(read_companion_sha(root))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
