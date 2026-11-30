from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import DEFAULT_DB_ALIAS, router
from django.db.models import Q


def update_roles_permissions(verbosity=2, interactive=True, using=DEFAULT_DB_ALIAS, **kwargs):
    try:
        Role = apps.get_model('trusts', 'Role')
        RolePermission = apps.get_model('trusts', 'RolePermission')
        Permission = apps.get_model('auth', 'Permission')
        ContentType = apps.get_model('contenttypes', 'ContentType')
    except LookupError:
        return
    if not router.allow_migrate_model(using, Role):
        return

    # This will hold the roles we're looking for as
    # (rolename (permissions))
    model_roles = {}
    for klass in apps.get_models():
        if hasattr(klass._meta, 'roles'):
            _process_roles(
                Permission, ContentType, model_roles, klass, klass._meta.roles, using,
            )
        elif hasattr(klass._meta, 'content_roles'):
            if hasattr(klass, 'get_content_model'):
                content_klass = klass.get_content_model()
                _process_roles(
                    Permission, ContentType, model_roles, content_klass,
                    klass._meta.content_roles, using,
                )

    # Find all the Roles and its Permission
    db_roles = {}
    for r in Role.objects.using(using).all():
        db_roles[r.name] = set(r.permissions.all())

    # Get all the diff between sets
    model_rolenames = set(model_roles.keys())
    db_rolenames = set(db_roles.keys())
    added_rolenames = model_rolenames - db_rolenames
    deleted_rolenames = db_rolenames - model_rolenames
    existing_rolenames = model_rolenames.intersection(db_rolenames)

    # Prepare rolepermissions for bulk op at the end
    bulk_add_rolepermissions = []
    q_del_rolepermissions = []
    deleted_role_ids = []
    # Process added roles
    for rolename in added_rolenames:
        r = Role(name=rolename)
        r.save(using=using)
        for p in model_roles[rolename]:
            bulk_add_rolepermissions.append(RolePermission(managed=True, permission=p, role=r))

    # Process existing roles
    for rolename in existing_rolenames:
        r = Role.objects.using(using).get(name=rolename)
        db_permissions = db_roles[rolename]
        model_permissions = model_roles[rolename]

        added_permissions = set(model_permissions) - set(db_permissions)
        for p in added_permissions:
            bulk_add_rolepermissions.append(RolePermission(managed=True, permission=p, role=r))

        deleted_permissions = set(db_permissions) - set(model_permissions)
        if len(deleted_permissions):
            q_del_rolepermissions.append((r, Q(managed=True, role=r, permission__in=deleted_permissions)))

    # Process deleted roles
    for rolename in deleted_rolenames:
        r = Role.objects.using(using).get(name=rolename)
        q_del_rolepermissions.append((r, Q(managed=True, role=r)))
        deleted_role_ids.append(r.pk)

    # Create the added role permissions
    RolePermission.objects.using(using).bulk_create(bulk_add_rolepermissions)
    if verbosity >= 2:
        for rolepermission in bulk_add_rolepermissions:
            print('Adding role(%s).rolepermission "%s"' % (rolepermission.role.name, rolepermission))

    # Remove the deleted role permissions
    for r, q in q_del_rolepermissions:
        qs = RolePermission.objects.using(using).filter(q)
        if verbosity >= 2:
            if qs.count() > 0:
                for rolepermission in qs.all():
                    print('Removing role(%s).rolepermission "%s"' % (rolepermission.role.name, rolepermission))
        qs.delete()

    # Remove the deleted role
    qs = Role.objects.using(using).filter(pk__in=deleted_role_ids, permissions__isnull=True)
    if verbosity >= 2:
        if qs.count() > 0:
            for role in qs.all():
                print('Removing role "%s"' % (role.name))
    qs.delete()


class Command(BaseCommand):
    help = 'Create Role objects linking to permission defined in models\'s meta class.'

    def handle(self, **options):
        self.verbosity = int(options.get('verbosity', 1))
        update_roles_permissions(**options)


def _process_roles(Permission, ContentType, model_roles, content_klass, roles, using):
    for rolename, perm_names in roles:
        if rolename not in model_roles:
            model_roles[rolename] = set()

        # Force looking up the content types in the current database
        # before creating foreign keys to them.
        ctype = ContentType.objects.db_manager(using).get_for_model(content_klass)

        model_roles[rolename].update([
            Permission.objects.using(using).get(
                content_type=ctype, codename=perm_name,
            )
            for perm_name in perm_names
        ])
