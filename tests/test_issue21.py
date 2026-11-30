from pathlib import Path

from django.test import SimpleTestCase


ROOT = Path(__file__).resolve().parents[1]


class ZeroDocumentationSurfaceTest(SimpleTestCase):
    def test_rst_describes_current_zero_surface(self):
        rst = (ROOT / "docs" / "source" / "index.rst").read_text()

        forbidden = (
            "trust_grant_q",
            "historical_group_grant_exists",
            "HistoricalGroupQueryCompiler",
            "from trusts.models import",
            "from trusts.backends import TrustModelBackend",
            "Content.grant",
            "Trust.associate_group",
            "TrustGroup.grant_permission",
            "948d666",
            "a0104be",
            "809d7c1",
            "31f9a586",
            "IIa",
            "C1",
            "Z1",
            "r7",
            "pair pin",
            "baton",
            "from trusts.core import Ref",
            ".registry.register(",
            "Along(",
            "handle.register(",
            "handle.register_permission_condition",
            "register_zero_content(handle, Receipt)",
            "View decorators remain core APIs",
            "filter_authorized_scopes",
        )
        self.assertEqual([name for name in forbidden if name in rst], [])

        required = (
            "pip install django-trusts-zero",
            "trusts.zero.apps.ZeroConfig",
            "trusts.zero.backends.TrustModelBackend",
            "from trusts.zero.models import",
            "granted",
            "register_zero_content",
            "register_zero_content(registry, Receipt)",
            "trusts.zero.urls",
            "from trusts.zero.decorators import P, R, K, G, O, permission_required",
            "2015--2026",
            "blob/dev/migrates.md",
            "django-trusts/blob/dev/docs/source/index.rst",
        )
        for name in required:
            with self.subTest(name=name):
                self.assertIn(name, rst)

    def test_sphinx_and_package_metadata_point_to_current_docs(self):
        conf = (ROOT / "docs" / "source" / "conf.py").read_text()
        self.assertIn('project = "django-trusts-zero"', conf)
        self.assertIn('author = "BeeDesk, Inc."', conf)
        self.assertIn('copyright = "2015-2026, BeeDesk, Inc."', conf)
        self.assertIn('version = "1.1.0b1"', conf)

        pyproject = (ROOT / "pyproject.toml").read_text()
        self.assertIn(
            'Documentation = "https://github.com/django-trusts/'
            'django-trusts-zero/blob/dev/docs/source/index.rst"',
            pyproject,
        )
        self.assertIn(
            'Core = "https://github.com/django-trusts/django-trusts"',
            pyproject,
        )
        self.assertIn(
            'Migration = "https://github.com/django-trusts/'
            'django-trusts-zero/blob/dev/migrates.md"',
            pyproject,
        )
        for stale in ("Issue 9", "Kernel =", "readthedocs.org", "blob/master/"):
            with self.subTest(stale=stale):
                self.assertNotIn(stale, pyproject)

    def test_readme_names_executable_zero_route(self):
        readme = (ROOT / "README.md").read_text()
        self.assertIn("executable 0.x → Zero route", readme)
        rst = (ROOT / "docs" / "source" / "index.rst").read_text()
        self.assertIn("executable 0.x → Zero route", rst)
        self.assertIn("django-trusts/blob/dev/docs/source/index.rst", rst)


class ZeroMigratesRouteTest(SimpleTestCase):
    """#152 Z-docs-r1: live guide is the executable route plus archive URLs."""

    CORE_ARCHIVE_BYTES = 211222
    TAG_URL = (
        "https://github.com/django-trusts/django-trusts/blob/"
        "migration-archive-pre-1.0/migrates.md"
    )
    SHA_URL = (
        "https://github.com/django-trusts/django-trusts/blob/"
        "7414886263faafb6edfb44c0c5fcf9fc8fa14e79/migrates.md"
    )
    PRE_CURATION_ZERO = "841004af49687c31c466ed03dbfd4f8ce9c7f153"

    def test_live_guide_is_executable_route_with_archaeology(self):
        path = ROOT / "migrates.md"
        text = path.read_text()
        size = path.stat().st_size

        self.assertIn(self.TAG_URL, text)
        self.assertIn(self.SHA_URL, text)
        self.assertIn(self.PRE_CURATION_ZERO, text)
        self.assertIn("executable 0.x → Zero route", text)
        self.assertIn("'trusts.zero.apps.ZeroConfig'", text)
        self.assertIn("trusts.zero.backends.TrustModelBackend", text)
        self.assertIn("from trusts.zero.models import", text)
        self.assertIn("0001_initial", text)
        self.assertIn("0002_trustgroup", text)
        self.assertIn("django-trusts>=1.1.0b1,<2", text)
        self.assertIn("# migrates.md — django-trusts-zero 1.1.0b1", text)
        self.assertIn("New (`django-trusts-zero==1.1.0b1`)", text)
        self.assertIn("django-trusts below `1.1.0b1`", text)
        self.assertIn(
            "Requires-Dist: django-trusts>=1.1.0b1,<2",
            text,
        )
        self.assertIn(
            "Confirm `pip` refuses django-trusts below `1.1.0b1` against this wheel "
            "(`django-trusts>=1.1.0b1,<2`)",
            text,
        )
        self.assertIn(
            "Confirm Zero package version is `1.1.0b1` and the django-trusts floor is "
            "`>=1.1.0b1,<2`",
            text,
        )
        self.assertNotIn("Leave Zero package version at `0.12.0.dev0`", text)
        self.assertNotIn("0.12.0.dev0", text)
        self.assertNotIn("1.0.0rc1", text)
        self.assertIn("does not call core scope machinery", text)
        self.assertNotIn("filter_scope_rows", text)
        self.assertNotIn("filter_authorized_scopes", text)
        self.assertNotIn("from trusts.core import PlanQueryCompiler", text)
        self.assertNotIn("from trusts.conditions import PermissionConditionNotQueryable", text)
        self.assertNotIn("donate_content_permission_conditions", text)
        self.assertIn("register_zero_meta_option_names", text)
        self.assertIn("from trusts.errors import PermissionConditionError", text)
        deleted_start = text.index("Deleted Zero model static methods")
        deleted_section = text[deleted_start:text.index("Arbitrary", deleted_start)]
        self.assertNotIn("backend.registry.get_permission_condition_record", deleted_section)
        self.assertNotIn("backend.registry.iter_permission_conditions", deleted_section)
        self.assertNotIn("iter_live_permission_conditions", deleted_section)
        self.assertNotIn("trusts.checks", deleted_section)
        self.assertNotIn("TrustsRegistry.conditions", deleted_section)
        self.assertIn(
            "Application code must not introspect stored named-filter records",
            deleted_section,
        )
        self.assertIn("set_condition_lookup", text)
        self.assertIn("include('trusts.zero.urls')", text)
        self.assertIn("create_trust_root", text)
        self.assertIn("grandfather_trust_group_permissions", text)
        self.assertIn("update_roles_permissions", text)
        self.assertLess(
            size,
            self.CORE_ARCHIVE_BYTES // 2,
            "live migrates.md must stay far below the Core archive "
            "(%s bytes, got %s)" % (self.CORE_ARCHIVE_BYTES, size),
        )
        for banned in (
            "# Issue #151 C1",
            "# Issue #8 recovery",
            "2.0.0.dev2",
            "# Zero #151 Z2",
            "# Zero #18",
            "# Zero #16",
            "# Archived: unpublished internal staircase",
        ):
            with self.subTest(banned=banned):
                self.assertNotIn(banned, text)

    def test_migrates_records_removed_get_short_model_name(self):
        text = (ROOT / "migrates.md").read_text()
        heading = "## Unused / removed `trusts.utils.get_short_model_name` (#217)"
        self.assertIn(heading, text)
        section = text[text.index(heading) : text.index("## Archaeology")]
        self.assertIn("strings → returned unchanged", section)
        self.assertIn("app_label.ObjectName", section)
        self.assertIn("other class objects → `''`", section)
        self.assertIn("issubclass(klass, Model)", section)
        self.assertIn("from trusts.utils import get_short_model_name", section)
        self.assertIn("utils.get_short_model_name", section)
        self.assertIn("get_short_model_name_lower", section)
        self.assertIn("app_label.model_name", section)
        self.assertIn(
            "https://github.com/django-trusts/django-trusts/pull/219",
            section,
        )
        self.assertIn(
            "https://github.com/django-trusts/django-trusts/issues/217",
            section,
        )
        self.assertNotIn("from Core", section)

    def test_zero_tree_does_not_vendor_core_archive(self):
        manifest = (ROOT / "MANIFEST.in").read_text()
        self.assertIn("include migrates.md", manifest)
        vendored = [
            path.relative_to(ROOT).as_posix()
            for path in ROOT.rglob("migrates.md")
            if path.resolve() != (ROOT / "migrates.md").resolve()
            and "site-packages" not in path.as_posix()
            and "/.deps/" not in path.as_posix()
        ]
        self.assertEqual(vendored, [])

    def test_condition_example_uses_get_registry(self):
        text = (ROOT / "migrates.md").read_text()
        heading = text.index("## Conditions (current rule)")
        fence_start = text.index("```python", heading)
        example = text[fence_start + len("```python") : text.index("```", fence_start + 9)]

        self.assertIn("ReceiptBackend().get_registry()", example)
        self.assertIn("registry.add_named_filter", example)
        self.assertIn("predicate=", example)
        self.assertNotIn("implementation_for_path", example)
        self.assertNotIn("configured_backend", example)
        self.assertNotIn("self.recorder", example)
        self.assertNotIn("TrustsRegistry", example)
        self.assertNotIn("handle.register_permission_condition", example)
        self.assertNotIn("backend.register_permission_condition", example)
        self.assertNotIn("set_condition_lookup", example)
        self.assertNotIn("conditions._ir", example)
