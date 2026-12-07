django-trusts-zero
==================

``django-trusts-zero`` is the concrete continuation of django-trusts 0.x.
Use it when an application needs the historical Trust/Content models, stored
Django identities, and a migration path from the 0.x package. The name is
unrelated to Zero Trust networking.

The package depends on the schema-neutral ``django-trusts`` 1.x core. Core is
a Python library; Zero owns the concrete Django application, models, backend,
and migration identity.

Install
-------

.. code-block:: bash

   pip install django-trusts-zero

Configure the explicit Zero application and backend:

.. code-block:: python

   INSTALLED_APPS = [
       "django.contrib.contenttypes",
       "django.contrib.auth",
       "trusts.zero.apps.ZeroConfig",
   ]

   AUTHENTICATION_BACKENDS = (
       "django.contrib.auth.backends.ModelBackend",
       "trusts.zero.backends.TrustModelBackend",
   )

Do not add ``"trusts"`` to ``INSTALLED_APPS``. The core package arrives as a
dependency and does not provide a Django application. ``ZeroConfig`` keeps
the historical app label ``trusts`` so existing migrations, tables, content
types, permissions, and stored rows retain their identities.

Concrete model API
----------------------

Representative imports are:

.. code-block:: python

   from trusts.zero.models import (
       Content,
       Junction,
       Trust,
       TrustGroup,
       TrustGroupPermission,
       TrustUserPermission,
   )

``Trust`` is the organization or scope tree. ``Content`` is the abstract
mixin for rows protected by a Trust. ``Junction`` supports an optional
through-model. ``TrustUserPermission`` and ``TrustGroupPermission`` persist
local grants; Django groups and roles provide membership and capability
ceilings.

Authorization
-------------

Object checks use Django's normal permission API:

.. code-block:: python

   allowed = request.user.has_perm("billing.read_receipt", receipt)

Zero's backend uses core ``PlanQueryCompiler``. Its supported relational
object decisions and authorized listings compile through the same registered
policy and remain fixed-query with respect to candidate count.

An ``auth.Permission`` matches an object only when ``Permission.content_type``
is that object's content type. A group that holds both a category
permission and a group permission grants each one only on its own model.
Asking the group permission about a category is a denial (``False``, and
the codename is absent from ``get_all_permissions``, ``get_group_permissions``,
and ``.permitted()``). ``user.has_perm`` takes the
permission string. The permission row is passed to ``.permitted()`` and
``filter_by_user_content_perm``. The string check does not raise, and
it does not read the codename. Django's active-superuser shortcut can
still make ``user.has_perm`` return ``True`` before this check runs.
``.permitted()``, enumeration, and Trust-row ``filter_by_user_content_perm``
do not copy that shortcut.

Filter before slicing or pagination:

.. code-block:: python

   page = Receipt.objects.permitted(request.user, "read")[:25]

``ContentQuerySet.permitted(user, permission)`` is Zero's Django-permission
codec over core ``granted``. ``get_permission`` resolves a Django permission for the
model. To list the Trust rows a user may administer, filter by the
permission held on the Trust row itself:

.. code-block:: python

   targets = Trust.objects.filter_by_user_content_perm(
       request.user,
       Trust,
       "change",
   )

That returns Trust rows where the user holds ``change_trust`` through a
trustee grant on the row, or through a TrustGroup local grant on the row
that is also in the group's global ceiling. It filters Zero's stored
grants directly and does not call core. It answers only Trust content;
any other content model returns an empty queryset. A permission for
another model, an unsaved permission, or a codename Trust does not
have also returns an empty queryset, as does a dotted label whose
app is not Trust's. The codename and Trust's own content type are
matched in the SQL, on the queryset's database, when the queryset is
evaluated. The caller's app label is not written into that predicate. Inactive or anonymous users also get an empty
queryset, and a ``:condition`` suffix is refused. Malformed, unsupported, or unregistered policy fails closed
on the other surfaces. List filtering for content rows still compiles
through core ``granted`` by way of ``.permitted(user, permission)``.

Register protected content
--------------------------

``ZeroConfig`` registers ``Trust`` at the end of ``models.py`` on
``TrustModelBackend().get_registry()``. A host application donates each
additional content model the same way, on that application's backend:

.. code-block:: python

   from receipts.backends import ReceiptBackend
   from trusts.zero.registration import register_zero_content

   registry = ReceiptBackend().get_registry()
   register_zero_content(registry, Receipt)
   registry.add_named_filter(
       Receipt, "own", predicate=lambda u, p, o: u == o.owner,
   )

``register_zero_content`` registers three complete paths. Direct
``TrustUserPermission`` uses ``permission=``. ``TrustGroup`` uses
explicit ``group=`` ending at Django ``auth.Group``; the compiler
appends ``Group.permissions``, and a local grant must contain that
permission. ``TrustGroupPermission`` keeps the role ceiling as ordinary
``permission=`` authorization. That role path does not appear in
``get_group_permissions``. Complete paths combine by OR.
``register_zero_relations`` performs only Zero's Trust-as-content
donation; host applications remain responsible for donating their own
content models. The catalog is built at the first permission question.
A later ``register`` or ``add_named_filter`` raises
``TrustsConfigurationError``.

Edit grants
-----------

Applications may edit ``TrustUserPermission`` and
``TrustGroupPermission`` through normal ORM workflows. Zero also supplies
authorization-aware helpers in ``trusts.zero.authorization``:

.. code-block:: python

   from trusts.zero.authorization import (
       associate_group_with_trust,
       grant_trust_group_permission,
       grant_trustee,
       revoke_trustee,
   )

   grant_trustee(actor, receipt, colleague, "read")
   associate_group_with_trust(actor, receipt, accountants)
   grant_trust_group_permission(actor, receipt, accountants, "read")
   revoke_trustee(actor, receipt, colleague, "read")

These helpers require administrative ``change`` authority. Group membership
and global ``Group.permissions`` changes can affect more than one Trust, so
real applications must still validate their own administrative workflows and
transaction boundaries.

Views and decorators
--------------------

Zero owns the reusable team views:

.. code-block:: python

   from django.urls import include, path

   urlpatterns = [
       path("", include("trusts.zero.urls")),
   ]

Their namespace is ``trusts`` (for example ``trusts:team_create`` and
``trusts:team_detail``). The legacy request decorator family lives on
Zero:

.. code-block:: python

   from trusts.zero.decorators import P, R, K, G, O, permission_required

Core's ``permission_required`` remains a Core API.

Supported versions and limits
-----------------------------

* Python 3.12, 3.13, and 3.14
* Django 6.1
* ``django-trusts>=1.1.0b1,<2``
* Named permission conditions are registration-time builders. Core
  invokes the callable once with symbolic ``(u, p, o)``, stores IR only,
  and never runs it during ``has_perm`` or ``.permitted()``.
* Configured group and permission model substitutions are not supported.
* This development release preserves the 0.x persisted identity, but not
  every historical convenience method or import path.

Migration and related projects
------------------------------

* `Zero executable 0.x → Zero route
  <https://github.com/django-trusts/django-trusts-zero/blob/dev/migrates.md>`_
* `Core authorization guide
  <https://github.com/django-trusts/django-trusts/blob/dev/docs/source/index.rst>`_
* `Supported Python and Django versions
  <https://github.com/django-trusts/django-trusts/blob/dev/docs/support-matrix.md>`_
* `GitHub-style relational example
  <https://github.com/django-trusts/django-trusts-gh-permissions>`_
* `Bounded Windows ACL example
  <https://github.com/django-trusts/django-trusts-windows-acl>`_
* `Runnable Zero application
  <https://github.com/django-trusts/django-trusts-example/tree/dev>`_

Contributor and build history lives in ``DEV.md``. The executable 0.x
→ Zero route, including archaeology pointers, lives in ``migrates.md``;
neither is the current API reference.

Copyright BeeDesk, Inc., 2015--2026. BSD-2-Clause.
