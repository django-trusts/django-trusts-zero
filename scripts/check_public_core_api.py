#!/usr/bin/env python3
"""Fail if trusts/zero imports django-trusts Core internals.

The public companion API is the modules Core's own docs import:
``trusts.apps``, ``trusts.backends``, ``trusts.decorators``,
``trusts.errors``, ``trusts.functions``, and ``trusts.models``.
``trusts.utils`` is not a public top-level module.
``trusts.compile``, ``trusts.plan``, ``trusts.inspect``,
``trusts.conditions``, and ``trusts.conditions._ir`` are catalog internals.

Those internals were imported again after they had been removed:
``841004a^`` loaded ``trusts.conditions._ir``, and ``bd6af1f`` /
``5a4c4ad`` imported ``trusts.plan`` and ``trusts.conditions``.
``fdf9cc5`` removed them. The older packaging test only names
``trusts.path`` and ``trusts.runtime``, so a plan or catalog import
still passes.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

# Modules Core documents for application code. Anything else under
# ``trusts.`` is an internal. ``trusts.utils`` is not on this list.
PUBLIC_MODULES = frozenset({
    'apps',
    'backends',
    'decorators',
    'errors',
    'functions',
    'models',
})

# Two-segment strings are also Django model labels (``trusts.Trust``,
# ``trusts.trust``). Only these tops are Core modules at that length.
INTERNAL_MODULES = frozenset({
    'catalog',
    'compile',
    'conditions',
    'context',
    'core',
    'inspect',
    'path',
    'plan',
    'query',
    'runtime',
    'trustee',
    'utils',
})


def main(argv: list[str]) -> int:
    root = ROOT
    args = argv[1:]
    if '--root' in args:
        root = Path(args[args.index('--root') + 1])
    errors = check_public_core_api(root)
    if errors:
        sys.stderr.write('\n'.join(errors) + '\n')
        return 1
    return 0


def check_public_core_api(root: Path | None = None) -> list[str]:
    """Return errors naming the public modules to use instead."""
    root = ROOT if root is None else Path(root)
    public = ', '.join('trusts.' + name for name in sorted(PUBLIC_MODULES))
    errors = []
    zero = root / 'trusts' / 'zero'
    if not zero.is_dir():
        return ['%s is missing. The check scans the Zero package.' % zero]
    for path in sorted(zero.rglob('*.py')):
        rel = path.relative_to(root).as_posix()
        try:
            tree = ast.parse(path.read_text(encoding='utf-8'))
        except SyntaxError as exc:
            errors.append('%s does not parse: %s' % (rel, exc))
            continue
        for node in ast.walk(tree):
            modules = []
            names = []
            if isinstance(node, ast.Import):
                for alias in node.names:
                    modules.append(alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules.append(node.module)
                names.extend(alias.name for alias in node.names)
            else:
                if isinstance(node, ast.Constant):
                    internal = _internal_module(node.value)
                    if internal:
                        errors.append(
                            '%s:%d names Core internal %s. Zero may import '
                            'only the public companion API: %s.'
                            % (rel, node.lineno, internal, public)
                        )
                continue
            for module in modules:
                if module != 'trusts' and not module.startswith('trusts.'):
                    continue
                parts = module.split('.')
                top = parts[1] if len(parts) > 1 else ''
                if module == 'trusts':
                    for name in names:
                        if name != 'zero' and name not in PUBLIC_MODULES:
                            errors.append(
                                '%s:%d imports trusts.%s. That is Core '
                                'internals. Import the public companion API '
                                'instead: %s.'
                                % (rel, node.lineno, name, public)
                            )
                    continue
                if top == 'zero':
                    continue
                if top not in PUBLIC_MODULES or any(
                    part.startswith('_') for part in parts[2:]
                ):
                    errors.append(
                        '%s:%d imports %s. That is Core internals. '
                        'Import the public companion API instead: %s.'
                        % (rel, node.lineno, module, public)
                    )
                elif any(name.startswith('_') for name in names):
                    for name in names:
                        if name.startswith('_'):
                            errors.append(
                                '%s:%d imports private name %s from %s. '
                                'Use the public companion API: %s.'
                                % (rel, node.lineno, name, module, public)
                            )
    return errors


def _internal_module(value: str) -> str | None:
    """A Core module path, not a Django model label or a Zero import."""
    if not isinstance(value, str) or not value.startswith('trusts.'):
        return None
    parts = value.split('.')
    if len(parts) < 2 or not all(part.isidentifier() for part in parts):
        return None
    top = parts[1]
    if top == 'zero' or top in PUBLIC_MODULES:
        return None
    if len(parts) == 2 and top not in INTERNAL_MODULES:
        return None
    return value


if __name__ == '__main__':
    sys.exit(main(sys.argv))
