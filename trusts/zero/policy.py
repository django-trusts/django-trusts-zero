"""Zero write-time policy and Django permission-string codec.

Write-time group ceiling helpers are stored-fact checks for
``TrustGroupPermission.clean`` and grandfathering. They are not a
query compiler.

``resolve_content_permission`` / ``reject_queryable_condition`` are the
Zero Django-permission codec. Generic core and GH take permission
instances.
"""

from django.db.models import Q

from trusts.errors import PermissionConditionError
from trusts.zero import get_permission_model


def reject_queryable_condition(perm, api_name):
    if _condition_suffix(perm):
        raise PermissionConditionError(
            '%s does not support permission conditions (%r). '
            'Trust-row filtering filters Trust rows by stored grants, not '
            'content rows. Use the unconditioned '
            'permission for this queryset, or ContentQuerySet.permitted '
            'for V1 declarative conditions on content rows.' % (api_name, perm)
        )


def resolve_content_permission(model, perm, using=None):
    """Resolve ``perm`` on the configured permission model.

    Accepts a permission instance, a codename (``read_category``), a bare
    action (``read`` → ``read_<model>``), or a dotted code
    (``app.read_category``). A dotted code keeps its codename exactly as
    written; only undotted input expands a bare action. A dotted app
    that is not ``model``'s app does not exist for this model: the
    lookup is not retargeted at ``(requested_app, model_name)``.

    Queryset list APIs must reject or compile ``:condition`` suffixes
    before using this helper to resolve the grant. This helper may still
    strip a leftover ``:condition`` when resolving a grant/revoke target;
    it must not be used alone to filter lists.
    """
    Permission = get_permission_model()
    if isinstance(perm, Permission):
        return perm

    app_label = model._meta.app_label
    model_name = model._meta.model_name
    perm = str(perm)
    if '.' in perm:
        parsed_app, perm, _cond = parse_perm_code(perm)
        if parsed_app.lower() != app_label.lower():
            raise Permission.DoesNotExist(
                '%s matching query does not exist.' % Permission._meta.object_name
            )
    else:
        perm = perm.partition(':')[0]
        if '_' not in perm:
            perm = '%s_%s' % (perm, model_name)

    rows = Permission.objects
    if using:
        rows = rows.using(using)
    return rows.get(
        codename=perm,
        content_type__app_label=app_label.lower(),
        content_type__model=model_name,
    )


def get_group_global_ceiling(group):
    """Permissions the group may exercise anywhere: Group.permissions ∪ roles.

    Role assignments are global ceiling only. They are not per-Trust grants.
    Custom group models must expose a ``permissions`` M2M to
    ``TRUSTS_PERMISSION_MODEL`` and a ``user`` related-query name for
    membership (the same conventions as ``auth.Group``).
    """
    Permission = get_permission_model()
    rows = Permission.objects
    db = getattr(getattr(group, '_state', None), 'db', None)
    if db:
        rows = rows.using(db)
    return rows.filter(
        Q(group=group) | Q(roles__groups=group)
    ).distinct()


def permission_in_global_ceiling(group, permission):
    if group is None or permission is None:
        return False
    return get_group_global_ceiling(group).filter(pk=permission.pk).exists()


def parse_perm_code(perm):
    """Split ``app_label.codename`` plus an optional ``:condition`` suffix.

    The condition is partitioned first so condition codes may contain
    underscores (``app.change_ticket:own_item``). Returns
    ``(applabel, codename, cond)``. ``cond`` is ``''`` when the
    permission has no suffix.
    """
    applabel, rest = perm.split('.', 1)
    codename, _sep, cond = rest.partition(':')
    return applabel, codename, cond


def _condition_suffix(perm):
    """``:code`` on a permission string, or ``''``.

    Dotted codes go through ``parse_perm_code``. A bare codename keeps
    the text after the first colon.
    """
    if not isinstance(perm, str):
        return ''
    head, sep, tail = perm.partition(':')
    if not sep:
        return ''
    if '.' not in head:
        return tail
    return parse_perm_code(perm)[2]
