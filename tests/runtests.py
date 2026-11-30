# see https://docs.djangoproject.com/en/stable/topics/testing/advanced/#using-the-django-test-runner-to-test-reusable-applications
import os
import sys
from pathlib import Path

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'tests.settings')
root = Path(__file__).resolve().parents[1].resolve()
kernel = Path(os.environ.get('KERNEL_CHECKOUT', root / '.deps' / 'django-trusts')).resolve()

cleaned = []
for p in sys.path:
    if '__editable__.django_trusts' in str(p):
        continue
    abs_p = Path(p or os.getcwd()).resolve()
    if abs_p in {root, kernel}:
        continue
    if (abs_p / 'trusts' / '__init__.py').is_file() and abs_p != kernel:
        continue
    cleaned.append(p)
sys.path[:] = cleaned
sys.meta_path[:] = [
    f for f in sys.meta_path
    if '__editable___django_trusts' not in getattr(f, '__module__', '')
]
sys.path_hooks[:] = [h for h in sys.path_hooks if '__editable___django_trusts' not in repr(h)]
if kernel.is_dir():
    sys.path.insert(0, str(kernel))
sys.path.append(str(root))

import django
from django.test.utils import get_runner
from django.conf import settings


# Existing Zero-owned suite plus historical modules copied from core
# 948d6666342377b9472debb57d4a1e26e81402d1 (STAGE 1). Core KERNEL_SUITE
# modules stay in core for STAGE 2.
NORMAL_SUITE = [
    'tests.test_appconfig',
    'tests.test_migrations',
    'tests.test_packaging',
    'tests.test_codec',
    'tests.test_trust_row_matrix',
    'tests.test_issue9',
    'tests.test_issue16',
    'tests.test_issue18',
    'tests.test_issue21',
    'tests.test_issue32',
    'tests.test_issue37',
    'tests.test_issue149',
    'tests.test_issue248',
    'tests.test_issue267',
    'tests.test_issue268',
    'tests.test_issue314',
    'tests.test_decorators',
    'tests.test_smoke',
    'tests.legacy.test_historical',
    'tests.legacy.test_issue4',
    'tests.legacy.test_issue8',
    'tests.legacy.test_issue23',
    'tests.legacy.test_issue29',
    'tests.legacy.test_issue54',
    'tests.legacy.test_issue67',
    'tests.legacy.test_issue70',
    'tests.legacy.test_issue72',
    'tests.legacy.test_issue75',
    'tests.legacy.test_issue77',
    'tests.legacy.test_issue80',
    'tests.legacy.test_issue85',
    'tests.legacy.test_issue87',
    'tests.legacy.test_issue89',
]


def runtests():
    django.setup()
    TestRunner = get_runner(settings)
    test_runner = TestRunner(verbosity=1, interactive=False)
    failures = test_runner.run_tests(NORMAL_SUITE)
    sys.exit(bool(failures))


if __name__ == '__main__':
    runtests()
