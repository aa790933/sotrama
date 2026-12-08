"""Seed company-scoped print template metadata without overwriting settings."""


def execute() -> None:
    from sotrama.sotrama.document_control import ensure_print_templates_for_existing_companies

    ensure_print_templates_for_existing_companies()
