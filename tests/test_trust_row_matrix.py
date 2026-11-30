"""Trust-row permission identity: one matrix over the grant surfaces.

A reported miss is a sample of its class. These cases cross the ways a
caller names a permission, which content type that permission belongs
to, how the grant is stored, and which Zero entry point is asked.
``filter_scope_rows`` is gone; the row filter does not delegate to it.
"""

from django.contrib.auth.models import AnonymousUser, Group, Permission, User
from django.contrib.contenttypes.models import ContentType
from django.core.management import call_command
from django.db.models.query import QuerySet
from django.test import TestCase

from tests.legacy.helpers import enable_local_group_grant
from tests.models import AutoAdminCategory, Category
from trusts.errors import PermissionConditionError
from trusts.models import PermittedUsersMixin
from trusts.zero.authorization import has_trust_row_perm
from trusts.zero.models import (
    Role, Trust, TrustGroup, TrustGroupPermission, TrustUserPermission,
)
from trusts.zero import query as zero_query
from trusts.zero import views as zero_views


class TrustRowPermissionMatrixTests(TestCase):
    def setUp(self):
        call_command('create_trust_root')
        self.alice = User.objects.create_user('matrix-alice', 'a@example.com', 'x')
        self.bob = User.objects.create_user('matrix-bob', 'b@example.com', 'x')
        self.inactive = User.objects.create_user(
            'matrix-idle', 'i@example.com', 'x', is_active=False,
        )
        self.superuser = User.objects.create_superuser(
            'matrix-sue', 's@example.com', 'x',
        )
        self.root = Trust.objects.get_root()
        self.org = Trust.objects.create(
            settlor=self.alice, trust=self.root, title='Matrix Org',
        )
        self.child = Trust.objects.create(
            settlor=self.alice, trust=self.org, title='Matrix Child',
        )
        self.other = Trust.objects.create(
            settlor=self.bob, trust=self.root, title='Matrix Other',
        )
        self.trust_ct = ContentType.objects.get_for_model(Trust)
        self.change_trust = Permission.objects.get(
            content_type=self.trust_ct, codename='change_trust',
        )
        self.add_trust = Permission.objects.get(
            content_type=self.trust_ct, codename='add_trust',
        )
        self.change_group = Permission.objects.get(
            content_type=ContentType.objects.get_for_model(Group),
            codename='change_group',
        )
        self.read_category = Permission.objects.get(
            content_type=ContentType.objects.get_for_model(Category),
            codename='read_category',
        )
        self.group = Group.objects.create(name='matrix-group')
        self.role = Role.objects.create(name='matrix-role')
        self.anon = AnonymousUser()


    def test_grant_paths_accept_only_a_trust_permission(self):
        for path in ('trustee', 'group', 'role'):
            for name, perm in self._forms():
                with self.subTest(path=path, perm=name):
                    self._reset()
                    self._grant(path, self.org, self.change_trust)
                    self._assert_rows(self.alice, perm, {self.org.pk})
            for name, perm in self._misses():
                with self.subTest(path=path, perm=name):
                    self._reset()
                    self._grant(path, self.org, self.change_trust)
                    # The stored grant is change_trust. A different
                    # permission must not select that row.
                    self._assert_rows(self.alice, perm, set())
                    self._reset()
                    # The stored grant IS the other model's permission.
                    # Both branches still return nothing.
                    if path == 'trustee':
                        TrustUserPermission.objects.create(
                            trust=self.org, entity=self.alice,
                            permission=self.change_group,
                        )
                    else:
                        self._grant(path, self.org, self.change_group)
                    self._assert_rows(self.alice, perm, set())


    def test_named_condition_raises_and_other_content_is_empty(self):
        self._grant('trustee', self.org, self.change_trust)
        for perm in (
            'change:own',
            'change_trust:own',
            'trusts.change_trust:own',
            'trusts.change_trust:never',
        ):
            with self.subTest(perm=perm):
                with self.assertRaises(PermissionConditionError):
                    Trust.objects.filter_by_user_content_perm(
                        self.alice, Trust, perm,
                    )
                with self.assertRaises(PermissionConditionError):
                    has_trust_row_perm(self.alice, self.org, perm)
                with self.assertRaises(PermissionConditionError):
                    Trust.objects.filter_by_user_content_perm(
                        self.inactive, Trust, perm,
                    )
        for content in (Category, AutoAdminCategory, self.org):
            with self.subTest(content=content):
                self.assertFalse(
                    Trust.objects.filter_by_user_content_perm(
                        self.alice, content, 'add',
                    ).exists()
                )
                self.assertFalse(
                    Trust.objects.filter_by_user_content_perm(
                        self.alice, content, self.read_category,
                    ).exists()
                )
        self.assertFalse(hasattr(zero_query, 'filter_scope_rows'))


    def test_principals_fail_closed_without_a_settlor_shortcut(self):
        self._grant('trustee', self.org, self.change_trust)
        self._assert_rows(self.bob, 'change', set())
        self._assert_rows(self.inactive, 'change', set())
        self._assert_rows(self.anon, self.change_trust, set())
        self._assert_rows(self.superuser, 'change', set())
        self.assertTrue(self.superuser.has_perm('trusts.change_trust', self.child))
        self.assertFalse(
            list(Trust.objects.permitted('change', self.superuser)),
        )
        self._reset()
        # Alice settlor of org and child, with no grant.
        self._assert_rows(self.alice, 'change', set())
        self.assertFalse(has_trust_row_perm(self.alice, self.org, 'change'))
        self.assertFalse(self.alice.has_perm('trusts.change_trust', self.org))
        self.assertFalse(self.alice.has_perm('trusts.change_trust', self.child))


    def test_root_exclusion_child_isolation_and_one_row(self):
        self._grant('trustee', self.root, self.change_trust)
        self._assert_rows(self.alice, 'change', set(), exclude_root=True)
        self._assert_rows(self.alice, 'change', {self.root.pk}, exclude_root=False)
        self.assertNotIn(self.org.pk, _pks(
            Trust.objects.filter_by_user_content_perm(
                self.alice, Trust, 'change', exclude_root=False,
            )
        ))
        self._reset()
        self._grant('trustee', self.org, self.change_trust)
        self._grant('group', self.org, self.change_trust)
        found = self._assert_rows(self.alice, self.change_trust, {self.org.pk})
        self.assertEqual(found, {self.org.pk})
        self.assertNotIn(self.child.pk, found)
        alice = self._reload(self.alice)
        # Parent hop: has_perm answers the child, the row filter answers
        # the row the grant is stored on. They are not the same question.
        self.assertFalse(alice.has_perm('trusts.change_trust', self.org))
        self.assertTrue(alice.has_perm('trusts.change_trust', self.child))
        self.assertTrue(has_trust_row_perm(alice, self.org, 'change'))
        self.assertFalse(has_trust_row_perm(alice, self.child, 'change'))


    def test_no_upward_hop_and_crossed_ceiling(self):
        self._grant('trustee', self.child, self.change_trust)
        self._assert_rows(self.alice, 'change', {self.child.pk})
        self._reset()
        self.group.user_set.add(self.alice)
        self.group.permissions.add(self.change_group)
        self.role.permissions.add(self.change_trust)
        self.role.groups.add(self.group)
        enable_local_group_grant(self.org, self.group, self.change_group)
        self._assert_rows(self.alice, 'change', set())
        self._assert_rows(self.alice, self.change_group, set())


    def test_ceiling_is_the_same_permission(self):
        self.group.user_set.add(self.alice)
        self.group.permissions.add(self.change_trust, self.add_trust)
        enable_local_group_grant(self.org, self.group, self.change_trust)
        self.group.permissions.remove(self.change_trust)
        self._assert_rows(self.alice, 'change', set())
        self.role.permissions.add(self.change_trust)
        self.role.groups.add(self.group)
        self._assert_rows(self.alice, 'change', {self.org.pk})


    def test_new_team_form_matches_the_change_row_filter(self):
        self._grant('group', self.org, self.change_trust)
        self._grant('trustee', self.root, self.change_trust, user=self.alice)
        for user in (self.alice, self.bob, self.inactive, self.superuser, self.anon):
            with self.subTest(user=getattr(user, 'username', 'anonymous')):
                form = zero_views.NewTeamForm(user=user)
                direct = Trust.objects.none()
                if getattr(user, 'pk', None):
                    direct = Trust.objects.filter_by_user_content_perm(
                        self._reload(user), Trust, 'change', exclude_root=True,
                    )
                self.assertEqual(
                    _pks(form.fields['trust'].queryset),
                    _pks(direct),
                )
        self.assertNotIn(
            self.root.pk,
            _pks(zero_views.NewTeamForm(user=self.alice).fields['trust'].queryset),
        )
        self.assertIn(
            self.org.pk,
            _pks(zero_views.NewTeamForm(user=self.alice).fields['trust'].queryset),
        )


    def test_list_and_object_paths_deny_a_foreign_permission(self):
        TrustUserPermission.objects.create(
            trust=self.org, entity=self.alice, permission=self.change_trust,
        )
        TrustUserPermission.objects.create(
            trust=self.org, entity=self.alice, permission=self.read_category,
        )
        TrustUserPermission.objects.create(
            trust=self.org, entity=self.alice, permission=self.change_group,
        )
        category = Category.objects.create(trust=self.org, name='matrix-cat')
        alice = self._reload(self.alice)
        code = 'trusts_zero_tests.read_category'
        self.assertEqual(
            alice.has_perm(code, category),
            category in list(Category.objects.permitted('read', alice)),
        )
        self.assertTrue(alice.has_perm(code, category))
        self.assertIn(
            alice.pk,
            _pks(PermittedUsersMixin.get_permitted_users(
                category, self.read_category,
            )),
        )
        self.assertFalse(
            Trust.objects.filter_by_user_content_perm(
                alice, Category, 'read',
            ).exists()
        )
        for perm in (self.change_group, 'auth.change_group'):
            with self.subTest(perm=perm):
                self.assertFalse(list(Trust.objects.permitted(perm, alice)))
                self.assertFalse(list(Category.objects.permitted(perm, alice)))
                self.assertFalse(
                    PermittedUsersMixin.get_permitted_users(category, perm).exists()
                )
                self.assertFalse(
                    PermittedUsersMixin.get_permitted_users(self.org, perm).exists()
                )
        self.assertFalse(list(Trust.objects.permitted(self.read_category, alice)))
        self.assertIn(category, list(Category.objects.permitted(self.read_category, alice)))
        self.assertFalse(
            PermittedUsersMixin.get_permitted_users(self.org, self.read_category).exists()
        )
        self.assertFalse(alice.has_perm('auth.change_group', category))
        self.assertFalse(alice.has_perm('auth.change_group', self.org))
        self.assertFalse(
            list(Category.objects.permitted('no_such_codename', alice)),
        )
        self.assertFalse(self.inactive.has_perm(code, category))
        self.assertFalse(list(Category.objects.permitted('read', self.inactive)))
        self.assertFalse(list(Category.objects.permitted('read', self.anon)))


    def test_permission_identity_is_checked_when_the_queryset_runs(self):
        group_ct = ContentType.objects.get_for_model(Group)
        routes = (
            ('manager', Trust.objects),
            ('db_manager', Trust.objects.db_manager('default')),
            ('using', Trust.objects.using('default')),
        )
        for path in ('trustee', 'group', 'role'):
            for name, perm in self._forms():
                for mutation in ('content_type', 'codename'):
                    for route, manager in routes:
                        with self.subTest(
                            path=path, perm=name, mutation=mutation, route=route,
                        ):
                            self._reset()
                            self._grant(path, self.org, self.change_trust)
                            alice = self._reload(self.alice)
                            qs = manager.filter_by_user_content_perm(alice, Trust, perm)
                            self.assertIn(self.org.pk, _pks(qs))
                            try:
                                row = Permission.objects.filter(pk=self.change_trust.pk)
                                if mutation == 'content_type':
                                    row.update(content_type=group_ct)
                                else:
                                    row.update(codename='change_trust_renamed')
                                self.assertFalse(qs.exists())
                                self.assertFalse(has_trust_row_perm(alice, self.org, perm))
                            finally:
                                Permission.objects.filter(pk=self.change_trust.pk).update(
                                    content_type=self.trust_ct,
                                    codename='change_trust',
                                )


    def test_new_team_form_queryset_sees_a_later_content_type_change(self):
        self._grant('trustee', self.org, self.change_trust)
        form = zero_views.NewTeamForm(user=self.alice)
        qs = form.fields['trust'].queryset
        self.assertIn(self.org.pk, _pks(qs))
        try:
            Permission.objects.filter(pk=self.change_trust.pk).update(
                content_type=ContentType.objects.get_for_model(Group),
            )
            self.assertFalse(qs.exists())
        finally:
            Permission.objects.filter(pk=self.change_trust.pk).update(
                content_type=self.trust_ct, codename='change_trust',
            )


    def test_content_list_sees_a_later_content_type_change(self):
        TrustUserPermission.objects.create(
            trust=self.org, entity=self.alice, permission=self.read_category,
        )
        category = Category.objects.create(trust=self.org, name='later-cat')
        alice = self._reload(self.alice)
        listed = Category.objects.permitted('read', alice)
        by_instance = Category.objects.permitted(self.read_category, alice)
        self.assertIn(category, list(listed.all()))
        self.assertIn(category, list(by_instance.all()))
        try:
            Permission.objects.filter(pk=self.read_category.pk).update(
                content_type=ContentType.objects.get_for_model(Group),
            )
            self.assertNotIn(category, list(listed.all()))
            self.assertNotIn(category, list(by_instance.all()))
        finally:
            Permission.objects.filter(pk=self.read_category.pk).update(
                content_type=ContentType.objects.get_for_model(Category),
                codename='read_category',
            )


    def test_foreign_app_with_the_same_model_name_is_not_a_trust_grant(self):
        foreign = _foreign_trust_permission('default')
        with self.assertRaises(Permission.DoesNotExist):
            Trust.objects.get_permission('other_app.change_trust')
        self.assertEqual(
            Trust.objects.get_permission('trusts.change_trust').pk,
            self.change_trust.pk,
        )
        alice = self._reload(self.alice)
        foreign_asks = (
            ('dotted', 'other_app.change_trust'),
            ('instance', foreign),
        )
        real_asks = (
            ('dotted', 'trusts.change_trust'),
            ('codename', 'change_trust'),
            ('action', 'change'),
            ('instance', self.change_trust),
        )
        for path in ('trustee', 'group', 'role'):
            self._reset()
            for trust in (self.root, self.org, self.child):
                self._grant(path, trust, foreign)
            for name, perm in foreign_asks + real_asks:
                for route, qs in self._routes(alice, perm):
                    with self.subTest(stored='foreign', path=path, perm=name, route=route):
                        self.assertEqual(_pks(qs), set())
                        for trust in (self.root, self.org, self.child):
                            self.assertFalse(has_trust_row_perm(alice, trust, perm))
            self._reset()
            self._grant(path, self.org, self.change_trust)
            for name, perm in foreign_asks:
                for route, qs in self._routes(alice, perm):
                    with self.subTest(stored='real', path=path, perm=name, route=route):
                        self.assertEqual(_pks(qs), set())
                        self.assertFalse(has_trust_row_perm(alice, self.org, perm))
                        self.assertFalse(has_trust_row_perm(alice, self.child, perm))
            for name, perm in real_asks:
                with self.subTest(stored='real', path=path, perm=name):
                    found = self._assert_rows(alice, perm, {self.org.pk})
                    self.assertNotIn(self.child.pk, found)
        self._probe_same_name_content_list(alice, foreign)


    def _routes(self, user, perm):
        built = Trust.objects.filter_by_user_content_perm(
            user, Trust, perm, exclude_root=False,
        )
        return (
            ('manager', Trust.objects.filter_by_user_content_perm(
                user, Trust, perm, exclude_root=False,
            )),
            ('db_manager', Trust.objects.db_manager('default').filter_by_user_content_perm(
                user, Trust, perm, exclude_root=False,
            )),
            ('using', Trust.objects.using('default').filter_by_user_content_perm(
                user, Trust, perm, exclude_root=False,
            )),
            ('construct_using', built.using('default')),
        )


    def _probe_same_name_content_list(self, alice, foreign):
        category_type = ContentType.objects.create(
            app_label='other_app', model='category',
        )
        foreign_read = Permission.objects.create(
            content_type=category_type,
            codename='read_category',
            name='Foreign read category',
        )
        category = Category.objects.create(trust=self.org, name='same-name')
        TrustUserPermission.objects.create(
            trust=self.org, entity=alice, permission=foreign,
        )
        TrustUserPermission.objects.create(
            trust=self.org, entity=alice, permission=foreign_read,
        )
        TrustUserPermission.objects.create(
            trust=self.org, entity=alice, permission=self.read_category,
        )
        self.assertIn(category, list(Category.objects.permitted('read', alice)))
        self.assertIn(
            category, list(Category.objects.permitted(self.read_category, alice)),
        )
        self.assertTrue(alice.has_perm('trusts_zero_tests.read_category', category))
        self.assertEqual(
            zero_query._list_permission(Category, 'other_app.read_category'),
            'other_app.read_category',
        )
        self.assertEqual(
            zero_query._list_permission(Trust, 'other_app.change_trust'),
            'other_app.change_trust',
        )
        for perm in ('other_app.read_category', foreign_read):
            self.assertNotIn(category, list(Category.objects.permitted(perm, alice)))
            self.assertFalse(alice.has_perm(
                perm if isinstance(perm, str) else 'other_app.read_category',
                category,
            ))
            self.assertFalse(
                PermittedUsersMixin.get_permitted_users(category, perm).exists()
            )
        for perm in ('other_app.change_trust', foreign):
            self.assertFalse(list(Trust.objects.permitted(perm, alice)))
            self.assertFalse(alice.has_perm('other_app.change_trust', self.org))
            self.assertFalse(alice.has_perm('other_app.change_trust', self.child))
            self.assertFalse(
                PermittedUsersMixin.get_permitted_users(self.org, perm).exists()
            )
            self.assertFalse(
                PermittedUsersMixin.get_permitted_users(self.child, perm).exists()
            )


    def _reload(self, user):
        if not getattr(user, 'pk', None):
            return user
        return User.objects.get(pk=user.pk)


    def _reset(self):
        TrustUserPermission.objects.all().delete()
        TrustGroupPermission.objects.all().delete()
        TrustGroup.objects.all().delete()
        self.group.permissions.clear()
        self.group.user_set.clear()
        self.role.permissions.clear()
        self.role.groups.clear()


    def _grant(self, path, trust, perm, user=None):
        user = self.alice if user is None else user
        if path == 'trustee':
            TrustUserPermission.objects.create(
                trust=trust, entity=user, permission=perm,
            )
            return
        self.group.user_set.add(user)
        if path == 'group':
            self.group.permissions.add(perm)
        elif path == 'role':
            self.role.permissions.add(perm)
            self.role.groups.add(self.group)
        else:
            raise AssertionError(path)
        enable_local_group_grant(trust, self.group, perm)


    def _forms(self):
        return (
            ('instance', self.change_trust),
            ('codename', 'change_trust'),
            ('dotted', 'trusts.change_trust'),
            ('action', 'change'),
        )


    def _misses(self):
        return (
            ('wrong_instance', self.change_group),
            ('wrong_codename', 'change_group'),
            ('wrong_app', 'auth.change_group'),
            ('wrong_app_same_codename', 'auth.change_trust'),
            ('missing_codename', 'nonexistent_permission'),
            ('missing_dotted', 'trusts.not_a_real_perm'),
            ('unsaved_instance', Permission(
                codename='change_trust', content_type=self.trust_ct,
            )),
        )


    def _assert_rows(self, user, perm, expect, exclude_root=True):
        user = self._reload(user)
        qs = Trust.objects.filter_by_user_content_perm(
            user, Trust, perm, exclude_root=exclude_root,
        )
        found = _pks(qs)
        self.assertEqual(found, expect)
        listed = list(qs)
        self.assertEqual(len(listed), len(expect))
        self.assertEqual(len({row.pk for row in listed}), len(expect))
        wide = _pks(Trust.objects.filter_by_user_content_perm(
            user, Trust, perm, exclude_root=False,
        ))
        for trust in (self.root, self.org, self.child, self.other):
            self.assertEqual(
                has_trust_row_perm(user, trust, perm),
                trust.pk in wide,
            )
        return found


class TrustRowAliasTests(TestCase):
    databases = {'default', 'other'}

    def test_same_pk_on_another_database_is_not_a_trust_grant(self):
        default_change = Permission.objects.using('default').get(
            codename='change_trust',
            content_type__app_label='trusts',
            content_type__model='trust',
        )
        collided_pk = default_change.pk
        other_group_ct = ContentType.objects.using('other').get(
            app_label='auth', model='group',
        )
        other_trust_ct = ContentType.objects.using('other').get(
            app_label='trusts', model='trust',
        )
        Permission.objects.using('other').filter(
            content_type=other_group_ct, codename='change_group',
        ).exclude(pk=collided_pk).update(codename='change_group_held')
        Permission.objects.using('other').filter(pk=collided_pk).update(
            content_type=other_group_ct,
            codename='change_group',
            name='Can change group',
        )
        real, _created = Permission.objects.using('other').get_or_create(
            content_type=other_trust_ct,
            codename='change_trust',
            defaults={'name': 'Can change trust'},
        )
        self.assertNotEqual(real.pk, collided_pk)
        collided = Permission.objects.using('other').get(pk=collided_pk)
        alice = User.objects.db_manager('other').create_user(
            'other-alice', 'other-alice@example.com', 'x',
        )
        root = Trust(id=1, title='other-root', settlor=alice)
        root.trust = root
        root.save(using='other')
        bad = Trust.objects.using('other').create(
            settlor=alice, trust=root, title='bad-org',
        )
        good = Trust.objects.using('other').create(
            settlor=alice, trust=root, title='good-org',
        )
        group = Group.objects.using('other').create(name='other-group')
        role = Role.objects.using('other').create(name='other-role')
        forms = (
            ('codename', 'change_trust'),
            ('dotted', 'trusts.change_trust'),
            ('action', 'change'),
            ('real_instance', real),
            ('default_instance', default_change),
            ('collided_instance', collided),
        )
        for path in ('trustee', 'group', 'role'):
            self._clear_other_grants()
            self._grant_other(path, bad, collided, alice, group, role)
            self._grant_other(path, good, real, alice, group, role)
            for route_name, manager in (
                ('db_manager', Trust.objects.db_manager('other')),
                ('using', Trust.objects.using('other')),
            ):
                for form_name, perm in forms:
                    with self.subTest(path=path, route=route_name, perm=form_name):
                        found = _pks(manager.filter_by_user_content_perm(
                            alice, Trust, perm, exclude_root=False,
                        ))
                        if form_name in ('default_instance', 'collided_instance'):
                            self.assertNotIn(bad.pk, found)
                            self.assertNotIn(good.pk, found)
                        else:
                            self.assertEqual(found, {good.pk})
                        self.assertEqual(manager.db, 'other')
                        self.assertFalse(has_trust_row_perm(alice, bad, perm))
                        if form_name not in ('default_instance', 'collided_instance'):
                            self.assertTrue(has_trust_row_perm(alice, good, perm))

    def test_foreign_app_on_another_database_is_not_a_trust_grant(self):
        alice = User.objects.db_manager('other').create_user(
            'foreign-alice', 'foreign-alice@example.com', 'x',
        )
        root = Trust(id=1, title='foreign-root', settlor=alice)
        root.trust = root
        root.save(using='other')
        org = Trust.objects.using('other').create(
            settlor=alice, trust=root, title='foreign-org',
        )
        child = Trust.objects.using('other').create(
            settlor=alice, trust=org, title='foreign-child',
        )
        real = Permission.objects.using('other').get(
            codename='change_trust',
            content_type__app_label='trusts',
            content_type__model='trust',
        )
        foreign = _foreign_trust_permission('other')
        group = Group.objects.using('other').create(name='foreign-group')
        role = Role.objects.using('other').create(name='foreign-role')
        foreign_asks = (
            ('dotted', 'other_app.change_trust'),
            ('instance', foreign),
        )
        real_asks = (
            ('dotted', 'trusts.change_trust'),
            ('codename', 'change_trust'),
            ('instance', real),
        )
        for path in ('trustee', 'group', 'role'):
            self._clear_other_grants()
            for trust, perm in (
                (root, foreign), (org, foreign), (child, foreign),
            ):
                self._grant_other(path, trust, perm, alice, group, role)
            for name, perm in foreign_asks + real_asks:
                for route, qs in self._other_routes(alice, perm):
                    with self.subTest(stored='foreign', path=path, perm=name, route=route):
                        self.assertEqual(_pks(qs), set())
                        for trust in (root, org, child):
                            self.assertFalse(has_trust_row_perm(alice, trust, perm))
            self._clear_other_grants()
            self._grant_other(path, org, real, alice, group, role)
            for name, perm in foreign_asks:
                for route, qs in self._other_routes(alice, perm):
                    with self.subTest(stored='real', path=path, perm=name, route=route):
                        self.assertEqual(_pks(qs), set())
                        self.assertFalse(has_trust_row_perm(alice, org, perm))
                        self.assertFalse(has_trust_row_perm(alice, child, perm))
            for name, perm in real_asks:
                for route, qs in self._other_routes(alice, perm):
                    with self.subTest(stored='real', path=path, perm=name, route=route):
                        self.assertEqual(_pks(qs), {org.pk})
                        self.assertTrue(has_trust_row_perm(alice, org, perm))
                        self.assertFalse(has_trust_row_perm(alice, child, perm))
                        self.assertFalse(has_trust_row_perm(alice, root, perm))


    def _other_routes(self, user, perm):
        built = Trust.objects.filter_by_user_content_perm(
            user, Trust, perm, exclude_root=False,
        )
        return (
            ('db_manager', Trust.objects.db_manager('other').filter_by_user_content_perm(
                user, Trust, perm, exclude_root=False,
            )),
            ('using', Trust.objects.using('other').filter_by_user_content_perm(
                user, Trust, perm, exclude_root=False,
            )),
            ('construct_using', built.using('other')),
        )


    def _clear_other_grants(self):
        TrustUserPermission.objects.using('other').all().delete()
        TrustGroupPermission.objects.using('other').all().delete()
        TrustGroup.objects.using('other').all().delete()

    def _grant_other(self, path, trust, perm, user, group, role):
        if path == 'trustee':
            TrustUserPermission.objects.using('other').create(
                trust=trust, entity=user, permission=perm,
            )
            return
        if user.pk not in set(group.user_set.values_list('pk', flat=True)):
            group.user_set.add(user)
        if path == 'group':
            group.permissions.add(perm)
        else:
            role.permissions.add(perm)
            role.groups.add(group)
        tg, _created = TrustGroup.objects.using('other').get_or_create(
            trust=trust, group=group,
        )
        QuerySet(TrustGroupPermission).using('other').bulk_create([
            TrustGroupPermission(trustgroup=tg, permission=perm),
        ])


def _pks(qs):
    return set(qs.values_list('pk', flat=True))


def _foreign_trust_permission(using):
    content_type, _created = ContentType.objects.using(using).get_or_create(
        app_label='other_app', model='trust',
    )
    permission, _created = Permission.objects.using(using).get_or_create(
        content_type=content_type,
        codename='change_trust',
        defaults={'name': 'Can change trust'},
    )
    return permission
