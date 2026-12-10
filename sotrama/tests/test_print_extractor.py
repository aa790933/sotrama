"""Prove the Builder Beta extractor matches what Frappe's macros pass to ``_()``.

The reference of record is ``devhelp/frappe``:

* ``frappe/templates/print_format/macros/*.html`` decides which layout string
  reaches ``_()`` — a field label only when the macro renders it, a table
  column header even without a label (``column.label or column.fieldname``),
  and never a Table's builder-time ``fields`` list;
* ``frappe/utils/translations.py`` strips the msgid before the lookup;
* ``frappe/gettext/extractors/utils.py`` defines the translatable-string rules
  and the ``_(...)`` pattern (one or three quotes);
* ``frappe/utils/jinja.py`` builds a sandboxed environment without the Jinja
  i18n extension, so ``{% trans %}`` is not a print-format construct.

The last test renders a fixture through the real macros with a recording
translator and asserts the rendered and extracted msgids are the same set.
"""

import copy
import importlib.util
import io
import json
import unittest
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent.parent

try:  # the repository convention: DB-touching suites use Frappe's base class
    from frappe.tests import IntegrationTestCase as _PrintTestCase
except ModuleNotFoundError:  # offline extraction audit without an installed Frappe
    from unittest import TestCase as _PrintTestCase


def _load_extractor():
    path = APP_ROOT / "sotrama" / "gettext" / "extractors" / "print_format.py"
    spec = importlib.util.spec_from_file_location("sotrama_print_format_extractor", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


extractor = _load_extractor()

# Strings Frappe's own templates pass to _(): they are Frappe-owned msgids,
# translated by frappe/locale/fr.po, never by an app catalogue.
FRAPPE_OWNED = {
    "Yes",
    "No",
    "DRAFT",
    "CANCELLED",
    "Typst block — content appears in the PDF",
}


def _record(layout, name="Extractor Fixture"):
    return {
        "doctype": "Print Format",
        "name": name,
        "doc_type": "Operational Task",
        "print_format_builder_beta": 1,
        "custom_format": 0,
        "format_data": json.dumps(layout),
    }


def _messages(layout):
    record = _record(layout)
    return [
        message for (_line, _function, message, _comments) in extractor.extract(io.BytesIO(json.dumps(record).encode()))
    ]


def _field(fieldtype, label, fieldname="field", **extra):
    return {"fieldname": fieldname, "fieldtype": fieldtype, "label": label, **extra}


class PrintExtractorConstructTest(_PrintTestCase):
    """One case per construct the Frappe macros support."""

    def test_table_builder_fields_list_is_not_extracted(self):
        """Table.html renders table_columns, not the legacy ``fields`` list."""
        layout = {
            "sections": [
                {
                    "label": "Items",
                    "columns": [
                        {
                            "fields": [
                                {
                                    "fieldname": "items",
                                    "fieldtype": "Table",
                                    "label": "Items Table",
                                    "options": "Stock Entry Detail",
                                    "table_columns": [
                                        {"fieldname": "item_code", "fieldtype": "Link", "label": "Item Code"}
                                    ],
                                    "fields": [
                                        {"fieldname": "idx", "fieldtype": "Int", "label": "Row Number"},
                                        {"fieldname": "item_name", "fieldtype": "Data", "label": "Designation"},
                                    ],
                                }
                            ]
                        }
                    ],
                }
            ]
        }
        messages = _messages(layout)
        self.assertIn("Items Table", messages)
        self.assertIn("Item Code", messages)
        self.assertNotIn("Row Number", messages)
        self.assertNotIn("Designation", messages)

    def test_merged_field_labels_are_not_extracted(self):
        """Table.html prints the child DocType's label for merged fields (line 106)."""
        layout = {
            "sections": [
                {
                    "columns": [
                        {
                            "fields": [
                                {
                                    "fieldname": "items",
                                    "fieldtype": "Table",
                                    "label": "Items Table",
                                    "table_columns": [{"fieldname": "item_code", "label": "Item Code"}],
                                    "merged_fields": [{"fieldname": "item_name", "label": "Merged Only Label"}],
                                }
                            ]
                        }
                    ]
                }
            ]
        }
        self.assertNotIn("Merged Only Label", _messages(layout))

    def test_label_less_macros_do_not_emit_their_label(self):
        """These macros never call _(df.label), and none extends Data.html."""
        layout = {
            "sections": [
                {
                    "columns": [
                        {
                            "fields": [
                                _field("Divider", "Divider Label"),
                                _field("Spacer", "Spacer Label"),
                                _field("Barcode", "Barcode Label"),
                                _field("Field Template", "Template Label"),
                                _field("Typst", "Typst Label"),
                            ]
                        }
                    ]
                }
            ]
        }
        messages = _messages(layout)
        for label in ("Divider Label", "Spacer Label", "Barcode Label", "Template Label", "Typst Label"):
            self.assertNotIn(label, messages)

    def test_labels_rendered_by_data_or_its_subclasses_are_extracted(self):
        """Data.html renders _(df.label); Check/Attach/AttachImage/Signature extend it."""
        layout = {
            "sections": [
                {
                    "columns": [
                        {
                            "fields": [
                                _field("Data", "Reference"),
                                _field("Link", "Company", options="Company"),
                                _field("Check", "Prepared"),
                                _field("Attach", "Evidence"),
                                _field("Attach Image", "Photo"),
                                _field("Signature", "Requester Signature"),
                                _field("Repeater", "Attachments", source="attachments"),
                            ]
                        }
                    ]
                }
            ]
        }
        messages = _messages(layout)
        for label in (
            "Reference",
            "Company",
            "Prepared",
            "Evidence",
            "Photo",
            "Requester Signature",
            "Attachments",
        ):
            self.assertIn(label, messages)

    def test_unlabelled_table_column_extracts_its_fieldname(self):
        """Table.html prints _(column.label or column.fieldname)."""
        layout = {
            "sections": [
                {
                    "columns": [
                        {
                            "fields": [
                                {
                                    "fieldname": "items",
                                    "fieldtype": "Table",
                                    "label": "Items Table",
                                    "table_columns": [
                                        {"fieldname": "qty", "fieldtype": "Float"},
                                        {"fieldname": "uom", "fieldtype": "Link", "label": "UOM"},
                                    ],
                                }
                            ]
                        }
                    ]
                }
            ]
        }
        messages = _messages(layout)
        self.assertIn("qty", messages)
        self.assertIn("UOM", messages)

    def test_html_body_translation_calls_are_extracted(self):
        """HTML.html renders the Jinja body, so its literal _() calls are msgids."""
        layout = {
            "sections": [
                {
                    "columns": [
                        {
                            "fields": [
                                _field(
                                    "HTML",
                                    "Metadata",
                                    html=(
                                        "<div>{{ _('Document Reference') }}</div>"
                                        '<div>{{ _("""Controlled copy""") }}</div>'
                                        "<div>{{ _('Revision', context='Print Format') }}</div>"
                                        "<div>{{ _('Label') }}: {{ _('Value') }}</div>"
                                    ),
                                )
                            ]
                        }
                    ]
                }
            ]
        }
        messages = _messages(layout)
        self.assertIn("Document Reference", messages)
        self.assertIn("Controlled copy", messages)
        self.assertIn("Revision", messages)
        self.assertIn("Label", messages)
        self.assertIn("Value", messages)
        self.assertNotIn("Metadata", messages)

    def test_static_text_lines_keep_their_rules(self):
        """StaticText.html renders _(line); signature rules and codes stay out."""
        layout = {
            "sections": [
                {
                    "columns": [
                        {
                            "fields": [
                                _field(
                                    "Static Text",
                                    "Ignored Label",
                                    text="Controlled Document\n______________________________\nSOTRAMA-01",
                                )
                            ]
                        }
                    ]
                }
            ]
        }
        messages = _messages(layout)
        self.assertIn("Controlled Document", messages)
        self.assertNotIn("______________________________", messages)
        self.assertNotIn("SOTRAMA-01", messages)
        self.assertNotIn("Ignored Label", messages)


class PrintFixtureRenderingAgreementTest(_PrintTestCase):
    """Render a fixture through the real macros and compare it with the extractor."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from sotrama.tests import test_print_translation as reference

        templates = reference._frappe_templates()
        if templates is None:
            raise unittest.SkipTest("Frappe print templates are not available here")
        try:
            import jinja2
        except ModuleNotFoundError:
            raise unittest.SkipTest("jinja2 is not available here") from None
        try:
            from bs4 import BeautifulSoup
        except ModuleNotFoundError:
            raise unittest.SkipTest("beautifulsoup4 is not available here") from None
        cls.reference = reference
        cls.BeautifulSoup = BeautifulSoup
        cls.environment = jinja2.Environment(
            loader=jinja2.FileSystemLoader(str(templates.parent)),
            autoescape=False,
            undefined=jinja2.DebugUndefined,
        )
        # The macro surface test_print_translation already emulates: styles and
        # scripts contribute no text, and content fieldtypes decide visibility.
        cls.environment.globals.update(
            {
                "frappe": reference.SimpleNamespace(
                    render_template=lambda *args, **kwargs: "",
                    utils=reference.SimpleNamespace(
                        get_image_thumbnail_uri=lambda src: src,
                        is_image=lambda src: False,
                        formatdate=lambda value, fmt=None: str(value),
                        format_datetime=lambda value, fmt=None: str(value),
                        get_user_time_format=lambda: "HH:mm",
                        get_abbr=lambda value: (value or "")[:2].upper(),
                    ),
                ),
                "include_style": lambda *args, **kwargs: "",
                "include_script": lambda *args, **kwargs: "",
                "content_fieldtypes": reference.CONTENT_FIELDTYPES,
                "field_attributes": lambda df: "",
                "resolve_class": lambda classes: " ".join(
                    name for name, enabled in (classes or {}).items() if enabled
                ),
            }
        )

    def _fixture_layout(self):
        return {
            "header": {
                "columns": [
                    {
                        "fields": [
                            _field("Data", "Company Name", "company"),
                            _field("Static Text", "Title", "job_card_title", text="TASK RECORD", custom=1),
                        ]
                    }
                ]
            },
            "sections": [
                {
                    "label": "Mission and Assignment",
                    "columns": [
                        {
                            "fields": [
                                _field("Data", "Mission Order Reference", "mission_order_reference"),
                                _field("Check", "Prepared", "prepared"),
                                _field("Attach", "Evidence", "evidence"),
                                _field("Signature", "Requester Signature", "requester_signature"),
                                _field("Repeater", "Attachments", "attachments", source="attachments"),
                            ]
                        }
                    ],
                },
                {
                    "label": "Items",
                    "columns": [
                        {
                            "fields": [
                                {
                                    "fieldname": "items",
                                    "fieldtype": "Table",
                                    "label": "Table Heading",
                                    "options": "Stock Entry Detail",
                                    "table_columns": [
                                        {"fieldname": "item_code", "fieldtype": "Link", "label": "Item Code"},
                                        {"fieldname": "qty", "fieldtype": "Float"},
                                    ],
                                    "fields": [{"fieldname": "item_name", "fieldtype": "Data", "label": "Builder Only"}],
                                },
                                _field(
                                    "HTML",
                                    "Metadata",
                                    "document_metadata",
                                    html="{{ _('Document Reference') }} / {{ _('Revision') }}",
                                ),
                                _field("Static Text", "Review", "review_text", text="Reviewed by\n____"),
                                _field("Typst", "Typst Label", "typst_block"),
                                _field("Divider", "Divider Label", "divider"),
                            ]
                        }
                    ],
                },
            ],
            "footer": {
                "columns": [
                    {
                        "fields": [
                            _field("Static Text", "Footer", "footer_text", text="Controlled Document"),
                        ]
                    }
                ]
            },
        }

    def _render_messages(self, layout):
        reference = self.reference
        recorded = []

        def recording(message, lang=None, context=None):
            recorded.append(str(message).strip())
            return f"⟦{message}⟧"

        self.environment.globals["_"] = recording
        layout = reference._normalise(layout)
        doc = reference._Doc("Sotrama Print Fixture", layout)
        for zone in (layout, layout.get("header"), layout.get("footer")):
            if not isinstance(zone, dict):
                continue
            for section in zone.get("sections") or [zone]:
                for column in section.get("columns") or []:
                    for field in column.get("fields") or []:
                        if field.get("fieldtype") == "HTML":
                            rendered = self.environment.from_string(field.get("html") or "").render(doc=doc)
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
            "print_format": reference.SimpleNamespace(show_label_colon=0, css=None),
            "print_settings": None,
            "lang": "fr",
            "layout_direction": "",
            "print_filename": None,
            "trigger_print_script": "",
        }
        self.environment.get_template("templates/print_format/print_format.html").render(**context)
        return recorded

    def test_rendered_and_extracted_msgids_agree_on_the_fixture(self):
        layout = self._fixture_layout()
        # _normalise() links every field back to its section, so each side gets
        # its own copy.
        rendered = set(self._render_messages(copy.deepcopy(layout)))
        extracted = set(_messages(copy.deepcopy(layout)))

        def ignorable(message):
            # Frappe-owned constants and untranslatable strings (signature rules,
            # document codes) are filtered by the reference rules, not the app.
            if message in FRAPPE_OWNED:
                return True
            return not extractor._is_translatable(message) or bool(
                extractor._DOCUMENT_CODE.fullmatch(message) and extractor._DIGIT.search(message)
            )

        rendered = {message for message in rendered if not ignorable(message)}
        extracted = {message for message in extracted if not ignorable(message)}
        self.assertEqual(rendered - extracted, set(), "rendered strings missing from the extractor")
        self.assertEqual(extracted - rendered, set(), "extracted strings the macros never render")
        self.assertIn("Item Code", rendered)
        self.assertIn("qty", rendered)
        self.assertIn("Requester Signature", rendered)
        self.assertNotIn("Builder Only", rendered | extracted)
