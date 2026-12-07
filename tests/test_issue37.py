"""Zero #37: donate first-party relations through public register()."""

import ast
import inspect
from pathlib import Path

from django.contrib.auth.models import Group, Permission, User
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from trusts.zero.models import (
    Role, Trust, TrustGroup, TrustGroupPermission, TrustUserPermission,
)
from trusts.zero.registration import (
    register_zero_direct,
    register_zero_group,
    register_zero_relations,
)
from tests.apps import TEST_BACKEND, ZERO_BACKEND, trust_rows
from tests.legacy.helpers import enable_local_group_grant, get_or_create_root_user
from tests.models import Category


ROOT = Path(__file__).resolve().parents[1]
STALE_269 = '71699ba35f960780fd9eb1a7fe027623584e8034'
STALE_253 = 'e085898277682a4ee3de5d49985053cba9979cbe'
STALE_R5B = '91e1fb690e14a88626ff3c1c05b137da96c6b254'
STALE_PIN = '8bfe6151b5a65af2d0667ab3a71680eecc90a691'
REGISTRATION = ROOT / 'trusts' / 'zero' / 'registration.py'
MIGRATES = ROOT / 'migrates.md'


class RegisterMigrationSurfaceTests(SimpleTestCase):
    def test_registration_uses_public_register_and_contains_grammar(self):
        source = REGISTRATION.read_text()
        self.assertIn('registry.register(', source)
        self.assertIn(
            "get_model(\n        'trusts', 'TrustUserPermission', require_ready=False,",
            source,
        )
        self.assertIn('trust=trust_user_permission', source)
        self.assertIn('trust=trust_group,', source)
        self.assertIn('trust=trust_group_permission', source)
        self.assertIn("group='group'", source)
        self.assertIn('t.permissions.contains(t.group.permissions)', source)
        self.assertNotIn(
            't.trustgroup.group.permissions.contains(', source,
        )
        self.assertIn(
            't.trustgroup.group.roles.permissions.contains(', source,
        )
        self.assertIn('t.permission', source)
        self.assertNotIn('register_relationship(', source)
        self.assertNotIn('permission_in(', source)
        self.assertNotIn(' in t.', source)
        for helper in (register_zero_direct, register_zero_group):
            helper_source = inspect.getsource(helper)
            self.assertNotIn('predicate=', helper_source, helper.__name__)
            tree = ast.parse(helper_source)
            self.assertEqual(
                [node for node in ast.walk(tree)
                 if isinstance(node, (ast.In, ast.NotIn))],
                [],
                helper.__name__,
            )

    def test_migrates_records_old_and_new_relationship_forms(self):
        text = MIGRATES.read_text()
        self.assertIn(
            'backend.register_relationship(\n'
            '    TrustUserPermission,\n'
            '    user="entity",\n'
            '    permission="permission",\n'
            '    content="trust__<reverse>",\n'
            ')',
            text,
        )
        self.assertIn(
            'condition=permission_in("trustgroup__group__permissions")',
            text,
        )
        self.assertIn(
            'condition=permission_in("trustgroup__group__roles__permissions")',
            text,
        )
        self.assertIn(
            'backend.register(\n'
            '    trust=TrustUserPermission,\n'
            '    user="entity",\n'
            '    permission="permission",\n'
            '    content="trust__<reverse>",\n'
            ')',
            text,
        )
        self.assertIn(
            'condition=lambda t: t.trustgroup.group.permissions.contains('
            't.permission)',
            text,
        )
        self.assertIn('group="group"', text)
        self.assertIn(
            'condition=lambda t: t.permissions.contains(t.group.permissions)',
            text,
        )
        self.assertIn(
            't.trustgroup.group.roles.permissions.contains(',
            text,
        )
        self.assertIn('register_relationship(', text)
        self.assertIn('permission_in(', text)
        self.assertIn("Python 'in' is unsupported", text)
        self.assertIn(
            'do not write `t.permission in t.trustgroup.group.permissions`',
            text,
        )

    def test_companion_pin_is_exact_django_trusts_candidate(self):
        ci = (ROOT / '.github' / 'workflows' / 'ci.yml').read_text()
        self.assertNotRegex(ci, r'[0-9a-f]{40}')
        self.assertNotIn('COMPANION_KERNEL_SHA:', ci)
        self.assertIn('python scripts/companion_pin.py', ci)
        self.assertNotIn(STALE_269, ci)
        self.assertNotIn(STALE_253, ci)
        self.assertNotIn(STALE_R5B, ci)
        self.assertNotIn(STALE_PIN, ci)
        self.assertNotIn('#211', ci)
        self.assertNotIn('C-methods', ci)


class PublicRegisterDonationTests(TestCase):
    def test_direct_group_and_role_ceilings_register_on_a_recorder(self):
        tup = trust_rows(Trust, TrustUserPermission, ZERO_BACKEND)
        self.assertEqual(len(tup), 1)
        self.assertEqual(tup[0]['content']['model'], 'trusts.Trust')
        self.assertEqual(tup[0]['user']['path'], 'entity')
        self.assertNotIn('condition', tup[0])

        tgp = trust_rows(Trust, TrustGroupPermission, ZERO_BACKEND)
        grouped = trust_rows(Trust, TrustGroup, ZERO_BACKEND)
        self.assertEqual(len(tgp), 1)
        self.assertEqual(len(grouped), 1)
        self.assertNotEqual(tgp[0].get('condition'), grouped[0].get('condition'))
        self.assertNotIn('group', tgp[0])
        self.assertEqual(grouped[0]['group']['path'], 'group')
        self.assertEqual(grouped[0]['permission']['path'], 'group__permissions')
        self.assertNotIn('permissions', grouped[0]['group']['path'])
        self.assertIn('roles', tgp[0]['condition'])
        self.assertIn('permissions', tgp[0]['condition'])
        self.assertNotIn('roles', grouped[0]['condition'])
        self.assertIn('permissions', grouped[0]['condition'])

    def test_donation_is_idempotent_zero_sql_and_stores_no_callable(self):
        with self.assertNumQueries(0):
            rows = trust_rows(Trust, backend=ZERO_BACKEND)
        self.assertEqual(len(rows), 3)
        for row in rows:
            condition = row.get('condition')
            self.assertFalse(callable(condition))


class PublicRegisterAuthorizationTests(TestCase):
    def setUp(self):
        get_or_create_root_user(self)
        call_command('create_trust_root')
        self.User = User
        self.Role = Role
        self.user = User.objects.create_user('iss37', 'iss37@example.com', 'x')
        self.user.is_active = True
        self.user.save()
        self.root = Trust.objects.get_root()
        self.org = Trust(settlor=self.user, trust=self.root, title='Iss37 Org')
        self.org.save()
        self.category = Category.objects.create(trust=self.org, name='iss37-cat')
        self.perm = Permission.objects.get(
            content_type=ContentType.objects.get_for_model(Category),
            codename='read_category',
        )
        self.group = Group.objects.create(name='iss37-group')
        self.group.user_set.add(self.user)
        self.code = 'trusts_zero_tests.read_category'

    def _reload(self):
        self.user = self.User.objects.get(pk=self.user.pk)

    def _assert_allowed(self):
        self._reload()
        self.assertTrue(self.user.has_perm(self.code, self.category))
        self.assertIn(
            self.category.pk,
            Category.objects.permitted(self.user, 'read').values_list(
                'pk', flat=True,
            ),
        )

    def _assert_denied(self):
        self._reload()
        self.assertFalse(self.user.has_perm(self.code, self.category))
        self.assertNotIn(
            self.category.pk,
            Category.objects.permitted(self.user, 'read').values_list(
                'pk', flat=True,
            ),
        )

    def _assert_local_grant_remains(self):
        self.assertTrue(
            TrustGroupPermission.objects.filter(
                trustgroup__trust=self.org,
                trustgroup__group=self.group,
                permission=self.perm,
            ).exists()
        )

    def test_live_policy_exposes_category_relations(self):
        self.assertEqual(
            len(trust_rows(Category, TrustUserPermission, TEST_BACKEND)), 1,
        )
        self.assertEqual(
            len(trust_rows(Category, TrustGroupPermission, TEST_BACKEND)), 1,
        )
        grouped = trust_rows(Category, TrustGroup, TEST_BACKEND)
        self.assertEqual(len(grouped), 1)
        self.assertEqual(grouped[0]['group']['path'], 'group')
        self.assertNotIn(
            'group', trust_rows(Category, TrustGroupPermission, TEST_BACKEND)[0],
        )

    def test_direct_user_grant_still_allows(self):
        from trusts.zero.models import TrustUserPermission as TUP

        TUP.objects.create(
            trust=self.org, entity=self.user, permission=self.perm,
        )
        self._reload()
        self.assertTrue(self.user.has_perm(self.code, self.category))

    def test_group_permissions_ceiling_still_allows(self):
        self.group.permissions.add(self.perm)
        enable_local_group_grant(self.org, self.group, self.perm)
        self._assert_allowed()

    def test_role_permissions_ceiling_still_allows(self):
        role, _created = self.Role.objects.get_or_create(name='iss37-public')
        role.permissions.add(self.perm)
        role.groups.add(self.group)
        enable_local_group_grant(self.org, self.group, self.perm)
        self._reload()
        self.assertTrue(self.user.has_perm(self.code, self.category))

    def test_missing_ceiling_still_denies(self):
        self._reload()
        self.assertFalse(self.user.has_perm(self.code, self.category))
        self.assertFalse(
            Category.objects.permitted(self.user, 'read').exists()
        )

    def test_removing_direct_group_ceiling_denies_with_local_grant(self):
        # Direct group-permission ceiling only. No role overlay.
        self.assertFalse(self.group.roles.exists())
        self.group.permissions.add(self.perm)
        enable_local_group_grant(self.org, self.group, self.perm)
        self._assert_allowed()

        self.group.permissions.remove(self.perm)
        self._assert_local_grant_remains()
        self.assertFalse(self.group.permissions.filter(pk=self.perm.pk).exists())
        self._assert_denied()

    def test_removing_role_ceiling_denies_with_local_grant(self):
        # Role-permission ceiling only. No direct Group.permissions overlay.
        role, _created = self.Role.objects.get_or_create(name='iss37-role')
        role.permissions.add(self.perm)
        role.groups.add(self.group)
        self.assertFalse(self.group.permissions.filter(pk=self.perm.pk).exists())
        enable_local_group_grant(self.org, self.group, self.perm)
        self._assert_allowed()

        role.permissions.remove(self.perm)
        self._assert_local_grant_remains()
        self.assertFalse(self.group.permissions.filter(pk=self.perm.pk).exists())
        self.assertFalse(role.permissions.filter(pk=self.perm.pk).exists())
        self._assert_denied()
