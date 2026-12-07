#!/usr/bin/env python3
"""Fail unless KERNEL_CHECKOUT HEAD is the requirements.txt companion pin.

Resolves ``git rev-parse HEAD`` at the checkout. The expected SHA is
read from requirements.txt by ``scripts/companion_pin.py``. This file
does not store a copy.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
_PIN = None


def _companion():
    global _PIN
    if _PIN is None:
        import importlib.util

        path = Path(__file__).resolve().parent / 'companion_pin.py'
        spec = importlib.util.spec_from_file_location('zero_companion_pin', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _PIN = module
    return _PIN


def read_companion_sha(root=None):
    """Companion SHA from requirements.txt. No second copy lives here."""
    return _companion().read_companion_sha(ROOT if root is None else root)


def check_companion_pin(root=None):
    """Errors from the single-pin rule. Empty means the tree is clean."""
    return _companion().check_companion_pin(ROOT if root is None else root)


def resolved_kernel_head(kernel_root: Path) -> str:
    """Return ``git rev-parse HEAD`` for the django-trusts checkout.

    Raises ``SystemExit`` if the path is not a git checkout whose HEAD
    can be resolved. Does not treat a printed pin as proven.
    """
    try:
        completed = subprocess.run(
            ['git', '-C', str(kernel_root), 'rev-parse', 'HEAD'],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = getattr(exc, 'stderr', None) or exc
        if isinstance(detail, str):
            detail = detail.strip() or exc
        raise SystemExit(
            'KERNEL_CHECKOUT HEAD could not be resolved at %s: %s'
            % (kernel_root, detail)
        ) from exc
    head = completed.stdout.strip()
    if not head:
        raise SystemExit('KERNEL_CHECKOUT HEAD is empty at %s' % kernel_root)
    return head


def assert_kernel_checkout_matches_head(kernel_root: Path, expected=None) -> str:
    """Fail unless the checkout at *kernel_root* is the exact candidate."""
    if expected is None:
        expected = read_companion_sha(ROOT)
    head = resolved_kernel_head(kernel_root)
    if head != expected:
        raise SystemExit(
            'KERNEL_CHECKOUT HEAD %s does not match the requirements.txt '
            'companion pin %s. That django-trusts.git@ line is the only '
            'pin; read it with scripts/companion_pin.py.'
            % (head, expected)
        )
    return head


def main() -> int:
    errors = check_companion_pin(ROOT)
    if errors:
        raise SystemExit('\n'.join(errors))
    kernel_root = Path(
        os.environ.get('KERNEL_CHECKOUT', ROOT / '.deps' / 'django-trusts')
    )
    expected = read_companion_sha(ROOT)
    env_pin = os.environ.get('COMPANION_KERNEL_SHA')
    if env_pin is not None and env_pin != expected:
        raise SystemExit(
            'COMPANION_KERNEL_SHA is set to %s. Do not set it. The only '
            'companion pin is the django-trusts.git@ line in requirements.txt '
            '(%s). CI must run scripts/companion_pin.py.'
            % (env_pin, expected)
        )
    if not kernel_root.is_dir():
        raise SystemExit(
            'KERNEL_CHECKOUT missing: %s (expected the requirements.txt '
            'companion pin %s)' % (kernel_root, expected)
        )
    head = assert_kernel_checkout_matches_head(kernel_root, expected)
    print('kernel_head', head)
    return 0


if __name__ == '__main__':
    sys.exit(main())
