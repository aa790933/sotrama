"""Render this app's print formats through Frappe's print templates in French.

A bench is not needed to prove what a printed page shows: the templates, the
catalogue and a stub document are enough. This harness

* compiles ``sotrama/locale/fr.po`` with babel and binds ``_`` the way
  ``frappe.utils.translations._`` behaves — strip the msgid, prefer
  ``msgid:context``, fall back to the untranslated string, no argument mixing;
* normalises each layout the way ``PrintFormatGenerator.set_field_renderers``
  does (``renderer`` from ``fieldtype``, ``section`` on every field) so the
  same macros run;
* renders ``templates/print_format/print_format.html`` and its macros
  (Data, StaticText, Table, Repeater, Signature) from the installed Frappe,
  with a minimal context and a stub document that supplies every field the
  layout touches;
* asserts that every renderer string the catalogue translates appears in
  French in the visible text, and that no English renderer string survives.

It skips only when Frappe's templates or Jinja/babel are unavailable; in CI the
integration job has all three, so a change that reintroduces English print
output fails the build.
"""

import html as html_module
import json
import os
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace

try:  # the repository convention: DB-touching suites use Frappe's base class
    from frappe.tests import IntegrationTestCase as _PrintTestCase
except ModuleNotFoundError:  # offline French audit without an installed Frappe
    from unittest import TestCase as _PrintTestCase

APP_ROOT = Path(__file__).resolve().parent.parent.parent
PRINT_FORMAT_GLOB = "print_format/**/*.json"
# frappe/printing/fieldtypes.py — fieldtypes the renderer treats as content.
CONTENT_FIELDTYPES = frozenset({"HTML", "Divider", "Spacer", "Field Template", "Image", "Barcode"})
# frappe/utils/print_format_generator.py:453
FIELD_RENDERERS = {"Markdown Editor": "Markdown"}
DOCUMENT_CODE = re.compile(r"[A-Z0-9][A-Z0-9._/-]*\Z")


class _VisibleText(HTMLParser):
    """Collect rendered text, ignoring markup, styles and scripts.

    ``convert_charrefs=True`` keeps ``d&#39;intervention`` in one data run, so a
    translated string containing an apostrophe is still found as a substring.
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ("style", "script") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)

    @property
    def text(self):
        return html_module.unescape(" ".join(self.parts))


def _frappe_templates():
    """Return Frappe's template directory, or None when Frappe is unavailable."""
    source = os.environ.get("SOTRAMA_FRAPPE_SOURCE")
    if source:
        candidate = Path(source) / "frappe" / "templates"
        return candidate if candidate.is_dir() else None
    try:
        import frappe
    except ModuleNotFoundError:
        return None
    return Path(frappe.get_app_path("frappe")) / "templates"


def _catalogue():
    """Return msgid -> msgstr exactly as get_all_translations exposes it."""
    from babel.messages.pofile import read_po

    with (APP_ROOT / "sotrama/locale/fr.po").open("rb") as po_file:
        catalog = read_po(po_file)

    translations = {}
    for message in catalog:
        if not message.id:
            continue
        value = message.string
        if isinstance(value, dict):
            value = value.get(None) or ""
        if not value:
            continue
        if message.context:
            translations[f"{message.id}:{message.context}"] = value
        translations.setdefault(message.id, value)
    return translations


def _bind(translations):
    """Bind ``_`` with the same lookup rules as frappe.utils.translations._."""

    def _(message, lang=None, context=None):
        raw = str(message)
        key = raw.strip()
        if context:
            translated = translations.get(f"{key}:{context}")
            if translated:
                return translated
        return translations.get(key) or raw

    return _


def _normalise(layout):
    """Mirror PrintFormatGenerator.set_field_renderers for one layout."""
    zones = [layout] + [zone for zone in (layout.get("header"), layout.get("footer")) if isinstance(zone, dict)]
    for zone in zones:
        for section in zone.get("sections") or [zone]:
            for column in section.get("columns") or []:
                for field in column.get("fields") or []:
                    fieldtype = field.get("fieldtype", "Data")
                    field["renderer"] = FIELD_RENDERERS.get(fieldtype) or fieldtype.replace(" ", "")
                    field["section"] = section
    return layout


class _Row(dict):
    def get_formatted(self, fieldname):
        return str(self.get(fieldname, ""))


class _Doc:
    """Stub document: every field the layout reads returns a printable value."""

    def __init__(self, doctype, layout):
        self.doctype = doctype
        self.name = "SOTRAMA-PRINT-TEST"
        self.docstatus = 1
        self.meta = SimpleNamespace(is_submittable=False)
        self._values = {}
        for fieldname, columns, source in _fields_used(layout):
            if source == "table":
                self._values[fieldname] = [_Row(dict.fromkeys(columns, "Valeur"))]
            elif source == "repeater":
                self._values[fieldname] = [_Row({"value": "Valeur"})]

    def get(self, fieldname=None):
        if not fieldname:
            return None
        return self._values.get(fieldname, "Valeur")

    def get_formatted(self, fieldname):
        return str(self.get(fieldname))


def _fields_used(layout):
    """Yield (fieldname, column fieldnames, kind) for the doc stub."""
    used = []
    sections = list(layout.get("sections") or [])
    for zone in (layout.get("header"), layout.get("footer")):
        if isinstance(zone, dict):
            sections.append(zone)
    for section in sections:
        for column in section.get("columns") or []:
            for field in column.get("fields") or []:
                if field.get("fieldtype") == "Table":
                    columns = [c.get("fieldname") for c in field.get("table_columns") or [] if c.get("fieldname")]
                    used.append((field.get("fieldname"), columns, "table"))
                elif field.get("fieldtype") == "Repeater":
                    used.append((field.get("source"), [], "repeater"))
    return used


def _renderer_strings(layout, doc):
    """Yield only strings the installed Frappe print templates pass to ``_()``."""

    def section_has_content(section):
        """Mirror the labelled-section visibility check in print_format.html."""
        for column in section.get("columns") or []:
            for field in column.get("fields") or []:
                if field.get("_hidden"):
                    continue
                fieldtype = field.get("fieldtype")
                if fieldtype in CONTENT_FIELDTYPES:
                    return True
                if fieldtype == "Static Text":
                    if (field.get("text") or "").strip():
                        return True
                elif fieldtype == "Typst":
                    if (field.get("typst") or "").strip():
                        return True
                elif fieldtype == "Repeater":
                    if field.get("source") and doc.get(field["source"]):
                        return True
                elif fieldtype == "Table":
                    rows = field.get("_rows")
                    if rows is None:
                        rows = doc.get(field.get("fieldname"))
                    if rows and field.get("table_columns"):
                        return True
                elif field.get("_value") or doc.get(field.get("fieldname")):
                    return True
        return False

    def walk(value, *, is_section=False):
        if isinstance(value, dict):
            label = value.get("label")
            fieldtype = value.get("fieldtype")
            # StaticText renders df.text; HTML renders its Jinja body. Neither
            # renderer displays the builder-only field label.
            if (
                fieldtype not in ("Static Text", "StaticText", "HTML")
                and isinstance(label, str)
                and label.strip()
                and (not is_section or section_has_content(value))
            ):
                yield "label", label
            if fieldtype in ("Static Text", "StaticText"):
                for line in (value.get("text") or "").split("\n"):
                    stripped = line.strip()
                    # Signature rules are visual separators, not translatable text.
                    if stripped and not re.fullmatch(r"[_\W]+", stripped):
                        yield "static", line
            elif fieldtype == "HTML":
                # Match the literal gettext calls used by Frappe's HTML renderer.
                for match in re.finditer(
                    r"""_\(\s*(['"])(.*?)\1\s*\)""", value.get("html") or ""
                ):
                    yield "html", match.group(2)
            for key, child in value.items():
                if key in {"label", "text", "html", "section"}:
                    continue
                # Table.html renders table_columns; the legacy ``fields`` list
                # is not consulted by the Builder Beta table renderer.
                if fieldtype == "Table" and key == "fields":
                    continue
                if key == "sections" and isinstance(child, list):
                    for section in child:
                        yield from walk(section, is_section=True)
                else:
                    yield from walk(child)
        elif isinstance(value, list):
            for child in value:
                yield from walk(child)

    yield from walk(layout)


class PrintTranslationRenderingTest(_PrintTestCase):
    """Prove the French catalogue reaches the rendered print HTML."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        templates = _frappe_templates()
        if templates is None:
            raise unittest.SkipTest("Frappe print templates are not available here")
        try:
            import jinja2
        except ModuleNotFoundError:
            raise unittest.SkipTest("jinja2 is not available here") from None
        try:
            catalogs = _catalogue()
        except ModuleNotFoundError:
            raise unittest.SkipTest("babel is not available here") from None
        try:
            from bs4 import BeautifulSoup
        except ModuleNotFoundError:
            raise unittest.SkipTest("beautifulsoup4 is not available here") from None

        cls.templates = templates
        cls.catalogs = catalogs
        cls.BeautifulSoup = BeautifulSoup
        # staticmethod: a plain function on the class would receive self as msgid.
        cls.translator = staticmethod(_bind(catalogs))
        cls.environment = jinja2.Environment(
            loader=jinja2.FileSystemLoader(str(templates.parent)),
            autoescape=False,
            undefined=jinja2.DebugUndefined,
        )
        cls.environment.globals.update(
            {
                "_": cls.translator,
                "frappe": SimpleNamespace(
                    render_template=lambda *args, **kwargs: "",
                    utils=SimpleNamespace(
                        get_image_thumbnail_uri=lambda src: src,
                        is_image=lambda src: False,
                        formatdate=lambda value, fmt=None: str(value),
                        format_datetime=lambda value, fmt=None: str(value),
                        get_user_time_format=lambda: "HH:mm",
                    ),
                ),
                "include_style": lambda *args, **kwargs: "",
                "include_script": lambda *args, **kwargs: "",
                "content_fieldtypes": CONTENT_FIELDTYPES,
                "field_attributes": lambda df: "",
                "resolve_class": lambda classes: " ".join(
                    name for name, enabled in (classes or {}).items() if enabled
                ),
            }
        )

    def _formats(self):
        for path in sorted((APP_ROOT / "sotrama").rglob(PRINT_FORMAT_GLOB)):
            record = json.loads(path.read_text(encoding="utf-8-sig"))
            if record.get("doctype") != "Print Format" or not record.get("format_data"):
                continue
            yield path, record

    def _render(self, record):
        raw_layout = json.loads(record["format_data"])
        layout = _normalise(raw_layout)
        doc = _Doc("Sotrama Print Fixture", layout)
        expected = list(_renderer_strings(layout, doc))

        # Mirror PrintFormatGenerator.prepare_html(): HTML fields are rendered
        # before print_format.html consumes df._html. The metadata fixture makes
        # the same translated labels observable without depending on site data.
        self.environment.globals["sotrama_document_metadata"] = (
            lambda _doc, _key: {
                "document_reference": "SOTRAMA-REF-001",
                "revision": "A",
            }
        )
        for zone in (layout, layout.get("header"), layout.get("footer")):
            if not isinstance(zone, dict):
                continue
            for section in zone.get("sections") or [zone]:
                for column in section.get("columns") or []:
                    for field in column.get("fields") or []:
                        if field.get("fieldtype") == "HTML":
                            rendered = self.environment.from_string(
                                field.get("html") or ""
                            ).render(doc=doc)
                            field["_html"] = self.BeautifulSoup(
                                f"<body>{rendered}</body>", "html5lib"
                            ).body.decode_contents()

        context = {
            "layout": layout,
            "doc": doc,
            "legacy": False,
            "for_chrome": False,
            "repeat_frame": False,
            "header": "",
            "footer": "",
            "chrome_layout_header": "",
            "chrome_layout_footer": "",
            "action_banner": "",
            "css": "",
            "print_style": None,
            "letterhead": None,
            "print_format": SimpleNamespace(show_label_colon=0, css=None),
            "print_settings": None,
            "lang": "fr",
            "layout_direction": "",
            "print_filename": None,
            "trigger_print_script": "",
        }
        html = self.environment.get_template("templates/print_format/print_format.html").render(**context)
        parser = _VisibleText()
        parser.feed(html)
        return html, parser.text, expected

    def test_every_print_format_renders_french_labels_and_static_text(self):
        expected_total = 0
        for path, record in self._formats():
            with self.subTest(print_format=path.parent.name):
                html, text, expected = self._render(record)
                self.assertIn("<html", html.lower())
                self.assertTrue(text.strip(), "the rendered print format produced no text")

                pairs = []
                for _kind, message in expected:
                    stripped = message.strip()
                    if DOCUMENT_CODE.fullmatch(stripped) and any(ch.isdigit() for ch in stripped):
                        self.assertEqual(self.translator(message), message, "a document code must not be translated")
                        continue
                    translated = self.catalogs.get(stripped)
                    self.assertTrue(
                        translated,
                        f"{path.parent.name}: renderer string {message!r} has no French "
                        "translation in sotrama/locale/fr.po, so the printed page stays English",
                    )
                    pairs.append((stripped, translated))

                expected_total += len(pairs)
                for message, translated in pairs:
                    self.assertIn(
                        translated,
                        text,
                        f"{path.parent.name}: {message!r} did not render as {translated!r}",
                    )

                # Remove the French renderings; anything left over is a leak.
                residual = text
                for _, translated in pairs:
                    residual = residual.replace(translated, " ")
                for message, _ in pairs:
                    self.assertNotIn(
                        message,
                        residual,
                        f"{path.parent.name}: the English string {message!r} survived into the print output",
                    )
        self.assertGreater(expected_total, 0, "no renderer string was checked")

    def test_repeater_and_signature_macros_translate_their_labels(self):
        """The app has no Repeater/Signature layout today; the macros still must translate."""
        layout = {
            "sections": [
                {
                    "label": "Signatures",
                    "columns": [
                        {
                            "fields": [
                                {
                                    "fieldtype": "Repeater",
                                    "label": "Attachments",
                                    "source": "attachments",
                                    "repeater_columns": [{"template": [{"t": "s", "v": "Attachments"}]}],
                                },
                                {"fieldtype": "Signature", "label": "Signature", "fieldname": "signature"},
                            ]
                        }
                    ],
                }
            ]
        }
        record = {
            "doctype": "Print Format",
            "name": "Sotrama macro coverage",
            "doc_type": "Fleet Vehicle",
            "format_data": json.dumps(layout),
        }
        html, text, _ = self._render(record)
        self.assertIn("<html", html.lower())
        for message in ("Signatures", "Attachments", "Signature"):
            translated = self.translator(message)
            if translated == message:
                continue
            self.assertIn(translated, text, f"{message!r} did not render as {translated!r}")


if __name__ == "__main__":
    unittest.main()
