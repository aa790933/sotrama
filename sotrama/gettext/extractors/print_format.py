"""Extract translatable labels and static text from Frappe Builder Beta formats.

Frappe ships no print-format extractor: ``frappe/babel_extractors.csv`` maps
DocType, report, web form, workspace and customisation JSON, while the strings a
Builder Beta layout renders live inside ``format_data`` — a JSON *string*, which
the DocType extractor never looks into. This module fills that gap and follows
the shape of the official extractors in ``frappe/gettext/extractors``: every
entry is ``(lineno, "_", message, [comment])``.

The strings are exactly the ones the runtime templates pass to ``_()``:

* ``templates/print_format/print_format.html`` — ``_(section.label)``
* ``templates/print_format/macros/{Data,Image,AttachImage,Repeater,Signature,
  Table}.html`` — ``_(df.label)`` and ``_(column.label)``
* ``templates/print_format/macros/StaticText.html`` — ``_(line)`` for every
  line of ``df.text``; that macro renders no label, so a Static Text ``label``
  (Frappe HR ships 19 such builder labels, all literally "Text") is never
  passed to ``_()`` and is not extracted here.
"""

import json
import re

# A document reference such as "E.MNT.03", "A1" or "VEH-001" is printed as-is,
# so extracting it would only ask translators to copy a code. A heading that
# happens to be a single upper-case word ("NOTES", "TOTAL") is still passed to
# _() by StaticText.html, so it must stay translatable: only strings that carry
# a digit are treated as codes.
_DOCUMENT_CODE = re.compile(r"[A-Z0-9][A-Z0-9._/-]*\Z")
_DIGIT = re.compile(r"\d")


def _is_translatable(value):
    return bool(re.search(r"[a-zA-Z]", value) and not value.startswith("fa fa-") and not value.endswith("px"))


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

    try:
        layout = json.loads(record.get("format_data") or "{}")
    except (TypeError, ValueError):
        return
    if not isinstance(layout, dict):
        return

    format_data_position = text.find('"format_data":')
    line_number = text.count("\n", 0, format_data_position) + 1 if format_data_position >= 0 else 1
    format_name = record.get("name") or "(unnamed Print Format)"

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
                        yield (
                            line_number,
                            "_",
                            line.strip(),
                            [f"Static text in Builder Beta Print Format '{format_name}'"],
                        )
            elif isinstance(label := value.get("label"), str) and _is_translatable(label):
                yield (
                    line_number,
                    "_",
                    label.strip(),
                    [f"Label in Builder Beta Print Format '{format_name}'"],
                )
            for key, child in value.items():
                if key not in {"label", "text"}:
                    yield from walk(child)
        elif isinstance(value, list):
            for child in value:
                yield from walk(child)

    yield from walk(layout)
