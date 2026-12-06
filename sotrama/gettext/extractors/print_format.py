"""Extract translatable labels and static text from Frappe Builder Beta formats."""

import json
import re

_NON_TRANSLATABLE_CODE = re.compile(r"[A-Z0-9][A-Z0-9._/-]*\Z")


def _is_translatable(value):
    return bool(re.search(r"[a-zA-Z]", value) and not value.startswith("fa fa-") and not value.endswith("px"))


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
                static_text = value.get("text") or ""
                for line in (static_text.split("\n") if isinstance(static_text, str) else []):
                    if (
                        line.strip()
                        and _is_translatable(line)
                        and not _NON_TRANSLATABLE_CODE.fullmatch(line.strip())
                    ):
                        yield (
                            line_number,
                            None,
                            line,
                            [f"Static text in Builder Beta Print Format '{format_name}'"],
                        )
            elif (value.get("fieldtype") or value.get("fieldname")) and isinstance(
                label := value.get("label"), str
            ) and _is_translatable(label):
                yield (
                    line_number,
                    None,
                    label,
                    [f"Label in Builder Beta Print Format '{format_name}'"],
                )

            for key, child in value.items():
                if key not in {"label", "text"}:
                    yield from walk(child)
        elif isinstance(value, list):
            for child in value:
                yield from walk(child)

    yield from walk(layout)
