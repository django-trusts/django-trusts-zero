"""Zero list/object adapters over public grants.

``ContentQuerySet``, ``ContentManager``, and ``TrustManager`` live here
so ``models.py`` stays declarative. Manager *attachment* remains on the
model classes.
"""

from django.db import models
from django.db.models import Exists, OuterRef, Q

from trusts.models import AuthorizedQuerySet, PermittedQuerySetMixin
from trusts.utils import parse_perm_code
from trusts.zero import (
    ROOT_PK,
    get_permission_model,
    supported_entity_contract,
    supported_permission_contract,
)
from trusts.zero.policy import (
    _condition_suffix,
    reject_queryable_condition,
    resolve_content_permission,
)


def django_permission_filter(qs, perm, user):
    """Zero Django-permission codec over ``PermittedQuerySetMixin.permitted``.

    A string becomes ``app_label.codename`` with no database read. A
    saved permission instance is passed through. A ``:code`` suffix is
    the ``conditions`` tuple. Listed backends compile that name in SQL
    on ``qs``'s database and fail closed.
    """
    if not (user is not None and user.is_authenticated and not user.is_anonymous and user.is_active):
        return qs.none()
    if not supported_entity_contract() or not supported_permission_contract():
        return qs.none()
    code = _condition_suffix(perm)
    permission = _list_permission(qs.model, perm)
    if permission is None:
        return qs.none()
    return PermittedQuerySetMixin.permitted(
        qs, permission, user, conditions=((code,) if code else ()),
    )


class ContentQuerySet(AuthorizedQuerySet):
    def permitted(self, perm, user):
        """Content the user may access via trustee or group local/global grants.

        SQL-filtered (paginate the returned QuerySet). Empty for inactive
        or anonymous principals. Group-derived access requires the
        TrustGroup local/global intersection; role-derived permissions
        participate only as the group's global ceiling. List results match
        ``has_perm`` on the supported relational paths. Superuser
        short-circuit is not duplicated (Django ModelBackend).

        A ``:condition`` suffix is passed as ``conditions=(code,)``.
        Filtering is the public permitted grant: relational rows AND
        the named filter, in SQL (paginate the returned QuerySet).
        An unknown code returns an empty queryset.

        The list algorithm is ``django_permission_filter``.
        """
        return django_permission_filter(self, perm, user)


class ContentManager(models.Manager.from_queryset(ContentQuerySet)):
    def get_permission(self, perm):
        if self.db:
            return resolve_content_permission(self.model, perm, using=self.db)
        return resolve_content_permission(self.model, perm)


class TrustQuerySet(ContentQuerySet):
    def filter_by_user_content_perm(self, user, content, perm_name, exclude_root=True, **kwargs):
        """Return Trust rows ``user`` holds ``perm_name`` on for Trust content.

        Row-administration semantics, restored from the historical direct
        ORM implementation (and adapted to the modern schema):

        - A Trust is included when ``user`` has the permission resolved
          for Trust content via a trustee grant **on that Trust row**, or
          via the TrustGroup local/global intersection on that row:
          a local ``TrustGroupPermission`` for the permission, group
          membership, and the permission in the group's global ceiling
          (``Group.permissions`` or a role's permissions). Role-derived
          permissions are the global ceiling, not a local assignment.
        - Only Trust content is answered. Any other content model
          returns an empty queryset: creating content under a Trust is
          not a question this method answers.
        - Parent-trust relations (``trust__trustees`` / ``trust__groups``)
          are not queried; the grant must be stored on the row itself.
        - Settlor identity is not a grant. Use ``has_perm(..., :own)``
          for settlor-only operations (not this queryset).
        - Inactive / anonymous principals yield an empty queryset.
        - ``exclude_root=True`` drops ``TRUSTS_ROOT_PK``.
        - ``filter_by_user_perm`` is unchanged (membership/trustee, no
          permission name).
        - Permission identity is part of the SQL, evaluated on this
          queryset's database. The content type is always Trust's own
          ``(app_label, model)``. A codename matches that codename on
          that content type. A dotted label whose app is not Trust's
          returns an empty queryset; the requested app is not written
          into the predicate. A permission instance matches its primary
          key, its content type, and its codename, and still has to be
          Trust's content type. Another model's permission, an unsaved
          instance, and an unknown codename yield an empty queryset and
          do not raise. Changing the permission row after this queryset
          is built is visible at evaluation.
        - A ``:condition`` suffix raises ``PermissionConditionError``.
          This API filters Trust rows by stored grants, so it does not
          compile V1 conditions (unlike ``ContentQuerySet.permitted``).
        """
        if 'group__user' in kwargs:
            raise TypeError('"%s" are invalid keyword arguments' % 'group__user')
        reject_queryable_condition(
            perm_name, 'Trust.objects.filter_by_user_content_perm'
        )
        if not (user is not None and user.is_authenticated and not user.is_anonymous and user.is_active):
            return self.none()
        if not supported_entity_contract() or not supported_permission_contract():
            return self.none()
        if not isinstance(content, type):
            content = content.__class__
        content = getattr(content._meta, 'concrete_model', content)
        if content is not self.model._meta.concrete_model:
            return self.none()
        identity = _permission_identity(content, perm_name)
        if identity is None:
            return self.none()
        db = self.db
        user_pk = user.pk
        trustee_model = self.model._meta.get_field('trustees').related_model
        trust_group_model = self.model._meta.get_field('trustgroups').related_model
        trustee_grant = Exists(
            trustee_model.objects.using(db).filter(
                trust=OuterRef('pk'),
                entity_id=user_pk,
                **_permission_lookups('permission', identity),
            )
        )
        group_grant = Exists(
            trust_group_model.objects.using(db).filter(
                trust=OuterRef('pk'),
                group__user__id=user_pk,
                **_permission_lookups('trustgrouppermissions__permission', identity),
            ).filter(
                Q(**_permission_lookups('group__permissions', identity))
                | Q(**_permission_lookups('group__roles__permissions', identity))
            )
        )
        qs = self.filter(trustee_grant | group_grant, **kwargs)
        if exclude_root and ROOT_PK is not None:
            qs = qs.exclude(pk=ROOT_PK)
        return qs.distinct()


class TrustManager(ContentManager.from_queryset(TrustQuerySet)):
    def get_or_create_settlor_default(self, settlor, defaults={}, **kwargs):
        if 'trust' in kwargs:
            raise TypeError('"%s" are invalid keyword arguments' % 'trust')
        if settlor is None:
            raise ValueError('"settlor" must has a value.')
        if settlor.is_anonymous:
            # @TODO -- Handle anonymous settings
            raise ValueError('Anonymous is not yet supported.')

        try:
            return self.get(settlor=settlor, title='', **kwargs), False
        except self.model.DoesNotExist:
            params = {k: v for k, v in kwargs.items() if '__' not in k}
            params.update(defaults)
            params.update({'title': '', 'trust_id': ROOT_PK})
            trust = self.model(**params)
            trust.save()
            return trust, True

    def get_root(self):
        return self.get(pk=ROOT_PK)

    def filter_by_user_perm(self, user, **kwargs):
        if 'group__user' in kwargs:
            raise TypeError('"%s" are invalid keyword arguments' % 'group__user')

        return self.filter(Q(groups__user=user) | Q(trustees__entity=user), **kwargs)


def _permission_identity(model, perm_name):
    """Codename pinned to ``model``'s own content type. No query.

    Returns ``(kind, pk, codename, app_label, model_name, ct_id)``.
    ``app_label`` and ``model_name`` are the protected model's, never
    the caller's. ``kind`` is ``'pk'`` for a saved permission instance
    and ``'code'`` for a string. ``ct_id`` is that instance's
    ``content_type_id``. ``None`` is no match: an unsaved instance, or a
    dotted app that is not the model's.
    """
    Permission = get_permission_model()
    app_label = model._meta.app_label
    model_name = model._meta.model_name
    if isinstance(perm_name, Permission):
        pk = perm_name.pk
        codename = getattr(perm_name, 'codename', None)
        ct_id = perm_name.content_type_id
        if (
            not pk or not ct_id or not isinstance(codename, str)
            or not codename or ':' in codename
        ):
            return None
        return ('pk', pk, codename, app_label, model_name, ct_id)
    text = '' if perm_name is None else str(perm_name)
    if '.' in text:
        parsed_app, codename, _cond = parse_perm_code(text)
        if parsed_app.lower() != app_label.lower():
            return None
    else:
        codename = text.partition(':')[0]
        if '_' not in codename:
            codename = '%s_%s' % (codename, model_name)
    if not codename:
        return None
    return ('code', None, codename, app_label, model_name, None)


def _permission_lookups(path, identity):
    """Lookups that pin one permission relation to ``identity``.

    All keys belong in a single ``filter()`` or ``Q`` so a many-to-many
    hop stays one join. ``app_label`` and ``model`` are the protected
    model's content type. An instance also pins ``content_type_id``, so
    a different content type cannot satisfy the same row.
    """
    kind, pk, codename, app_label, model_name, ct_id = identity
    lookups = {
        '%s__codename' % path: codename,
        '%s__content_type__app_label' % path: app_label,
        '%s__content_type__model' % path: model_name,
    }
    if kind == 'pk':
        lookups['%s__pk' % path] = pk
        lookups['%s__content_type_id' % path] = ct_id
    return lookups


def _list_permission(model, perm):
    """Permission token for ``ContentQuerySet.permitted``. No query.

    A saved instance is returned as itself. A string becomes
    ``app_label.codename`` so core compiles the codename in SQL on the
    queryset's database. A dotted app is the one the caller wrote; this
    codec does not rewrite it onto the model. An unsaved instance is
    ``None``.
    """
    Permission = get_permission_model()
    if isinstance(perm, Permission):
        if not getattr(perm, 'pk', None):
            return None
        codename = getattr(perm, 'codename', None)
        if not isinstance(codename, str) or not codename or ':' in codename:
            return None
        return perm
    text = '' if perm is None else str(perm)
    if '.' in text:
        app_label, codename, _cond = parse_perm_code(text)
        app_label = app_label.lower()
    else:
        app_label = model._meta.app_label
        codename = text.partition(':')[0]
        if '_' not in codename:
            codename = '%s_%s' % (codename, model._meta.model_name)
    if not app_label or not codename:
        return None
    return '%s.%s' % (app_label, codename)
