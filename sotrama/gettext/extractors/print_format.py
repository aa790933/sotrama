"""Extract translatable labels and static text from Frappe Builder Beta formats.

Frappe ships no print-format extractor: ``frappe/babel_extractors.csv`` maps
DocType, report, web form, workspace and customisation JSON, while the strings a
Builder Beta layout renders live inside ``format_data`` — a JSON *string*, which
the DocType extractor never looks into. This module fills that gap and follows
the shape of the official extractors in ``frappe/gettext/extractors``: every
entry is ``(lineno, "_", message, [comment])`` and the line number is resolved
per string with the same key lookup the official extractors use
(``get_line_number`` in ``frappe/gettext/extractors/utils.py``), never one
shared line for the whole file.

The strings are exactly the ones the runtime templates pass to ``_()``:

* ``templates/print_format/print_format.html`` — ``_(section.label)``
* Print-format field macros — _(df.label) and _(column.label)
* StaticText.html — _(line) for every line of df.text; that macro renders no
  label, so a Static Text label
  (Frappe HR ships 19 such builder labels, all literally "Text") is never
  passed to _() and is not extracted here;
* HTML.html — literal _('message') calls inside the field's Jinja body; its
  Builder Beta label is not rendered;
* Table.html — _(df.label), _(column.label or column.fieldname) and the alt
  text of image cells. The element's builder-time ``fields`` list and the
  ``merged_fields`` labels are never passed to _(), so they are not extracted;
* Barcode/Divider/Spacer/FieldTemplate/Typst macros render no field label and
  do not extend Data.html, so their labels stay out of the catalogue.
"""

import json
import re

# Document references are printed as configured and are never translated.
# so extracting it would only ask translators to copy a code. A heading that
# happens to be a single upper-case word ("NOTES", "TOTAL") is still passed to
# _() by StaticText.html, so it must stay translatable: only strings that carry
# a digit are treated as codes.
_DOCUMENT_CODE = re.compile(r"[A-Z0-9][A-Z0-9._/-]*\Z")
_DIGIT = re.compile(r"\d")
# Same shape as frappe.gettext.extractors.utils.TRANSLATE_PATTERN (line 4):
# one or three quotes; an optional context= argument is not a catalogue key.
_JINJA_TRANSLATION = re.compile(r"""_[(]\s*(['"]{1,3})((?:(?!\1).)*)\1\s*(?=[,)])""", re.S)
# Macros that render no field label: none of these extends Data.html and none
# contains _(df.label) in frappe/templates/print_format/macros/, so a label on
# such a Builder element is builder-only text and never reaches _().
_LABELLESS_FIELDTYPES = frozenset(
    {"Barcode", "Divider", "FieldTemplate", "HTML", "Spacer", "StaticText", "Typst"}
)


def _is_translatable(value):
    """Apply the four rules of ``frappe.gettext.extractors.utils.is_translatable``.

    Frappe skips icons (``fa fa-*``), pixel sizes (``*px``) and code
    expressions (``eval:*``); the fourth rule matters here because a Builder
    field may be labelled from a document expression such as
    ``eval:doc.status``, which is code, not language.
    """
    return bool(
        re.search(r"[a-zA-Z]", value)
        and not value.startswith("fa fa-")
        and not value.endswith("px")
        and not value.startswith("eval:")
    )


def get_line_number(text, key, value):
    """Return the line of the ``"key": "value"`` pair in the JSON ``text``.

    Mirrors ``frappe/gettext/extractors/utils.py``. A Builder Beta layout stores
    its layout as a JSON *string*, so the strings inside it appear in the file as
    escaped pairs (``\\"label\\":\\"Fleet Number\\"``) on the line that holds
    ``format_data``; both renderings are looked up, and ``None`` is returned when
    the pair is not found so the caller can fall back.
    """
    encoded_key, encoded_value = json.dumps(key), json.dumps(value)
    escaped_key, escaped_value = encoded_key.replace('"', '\\"'), encoded_value.replace('"', '\\"')
    needles = (
        f"{encoded_key}: {encoded_value}",
        f"{encoded_key}:{encoded_value}",
        f"{escaped_key}: {escaped_value}",
        f"{escaped_key}:{escaped_value}",
        escaped_value,
    )
    for needle in needles:
        index = text.find(needle)
        if index >= 0:
            return text.count("\n", 0, index) + 1
    return None


def is_translatable_static_text_line(line):
    """Return whether Frappe passes this Static Text line to ``_()``.

    ``print_format/macros/StaticText.html`` renders ``df.text`` line by line
    (``_(line)``), so a multi-line block is never one gettext message. Pure
    document references are rendered unchanged and stay out of the catalogue.
    """
    stripped = (line or "").strip()
    if not stripped or not _is_translatable(stripped):
        return False
    return not (_DOCUMENT_CODE.fullmatch(stripped) and _DIGIT.search(stripped))


def extract(fileobj, *args, **kwargs):
    """Extract the strings that Frappe's Builder Beta renderer passes to ``_()``."""
    text = fileobj.read().decode("utf-8")
    try:
        record = json.loads(text)
    except (TypeError, ValueError):
        return

    if not isinstance(record, dict) or record.get("doctype") != "Print Format":
        return
    if record.get("print_format_builder_beta") not in (1, "1", True):
        return
    if record.get("custom_format") not in (0, "0", False, None):
        return

    format_data = record.get("format_data")
    if isinstance(format_data, str):
        try:
            layout = json.loads(format_data or "{}")
        except (TypeError, ValueError):
            return
    elif isinstance(format_data, dict):
        # Prettified exports may already carry the decoded layout; reading it
        # lets each string resolve to its own physical line.
        layout = format_data
    else:
        return
    if not isinstance(layout, dict):
        return

    format_data_position = text.find('"format_data":')
    layout_line = text.count("\n", 0, format_data_position) + 1 if format_data_position >= 0 else 1
    format_name = record.get("name") or "(unnamed Print Format)"

    def location(key, value):
        return get_line_number(text, key, value) or layout_line

    def walk(value):
        if isinstance(value, dict):
            fieldtype = value.get("fieldtype")
            if fieldtype in ("Static Text", "StaticText"):
                # StaticText.html renders df.text only — never _(df.label).
                static_text = value.get("text") or ""
                for line in (static_text.split("\n") if isinstance(static_text, str) else []):
                    if is_translatable_static_text_line(line):
                        # frappe._ strips the msgid before looking it up, so the
                        # catalogue key must be the stripped line.
                        message = line.strip()
                        yield (
                            location("text", line),
                            "_",
                            message,
                            [f"Static text in Builder Beta Print Format '{format_name}'"],
                        )
            elif fieldtype == "HTML":
                # HTML.html renders the prepared Jinja body, not df.label.
                html = value.get("html") or ""
                for match in _JINJA_TRANSLATION.finditer(html):
                    message = match.group(2).strip()
                    if _is_translatable(message):
                        yield (
                            location("html", html),
                            "_",
                            message,
                            [f"HTML text in Builder Beta Print Format '{format_name}'"],
                        )
            elif (
                (fieldtype or "").replace(" ", "") not in _LABELLESS_FIELDTYPES
                and isinstance(label := value.get("label"), str)
                and _is_translatable(label)
            ):
                yield (
                    location("label", label),
                    "_",
                    label.strip(),
                    [f"Label in Builder Beta Print Format '{format_name}'"],
                )
            if fieldtype == "Table":
                # Table.html prints _(column.label or column.fieldname) (line 65),
                # so an unlabelled column is still a translatable header.
                for column in value.get("table_columns") or []:
                    if not isinstance(column, dict) or (column.get("label") or "").strip():
                        continue
                    fieldname = (column.get("fieldname") or "").strip()
                    if fieldname and _is_translatable(fieldname):
                        yield (
                            location("fieldname", fieldname),
                            "_",
                            fieldname,
                            [f"Table column of Builder Beta Print Format '{format_name}'"],
                        )
            for key, child in value.items():
                # A Table renders table_columns and merged_fields; its legacy
                # ``fields`` list is builder-time data the template never reads,
                # and merged-field labels come from the child DocType meta
                # (Table.html line 106), not from the layout.
                if fieldtype == "Table" and key in {"fields", "merged_fields"}:
                    continue
                if key not in {"label", "text", "html"}:
                    yield from walk(child)
        elif isinstance(value, list):
            for child in value:
                yield from walk(child)

    yield from walk(layout)
