# Print template metadata

Sotrama prints a controlled document reference on its vouchers and registers. The
reference is not hard-coded in the print formats: each company owns the code,
title, revision and effective date, so a site can reissue a document without a
code change.

## Where it lives

`Sotrama Settings` → **Print Templates** (`print_templates`, permission level 1, so
only System Manager reads or writes it). Each row is one `Sotrama Print Template`,
scoped to a **Company** and a **Document Key**.

| Field | Meaning |
| --- | --- |
| `company` | Company the row applies to. Never shared across companies. |
| `document_key` | Stable key that a print format or report asks for, e.g. `goods_receipt_voucher`. |
| `document_reference` | Controlled code shown on the sheet, e.g. `E.LOG.04`. |
| `title`, `revision`, `effective_from` | Title, revision and the date the row becomes visible. |
| `status` | `Planned`, `Active` or `Retired`. Only `Active` rows are printed. |
| `target_type` / `target_name` | The shipped Print Format or Report that carries the metadata. |

Only one `Active` row per company and document key is allowed; a second one raises
*Print template configuration error*. A row whose `effective_from` is in the future
is treated as not configured yet.

## Document keys

| Key | Code | Status | Target |
| --- | --- | --- | --- |
| `logistics_plan` | E.LOG.01 | Active | Print Format *Logistics Plan* (Fleet Logistics Plan) |
| `operational_task_record` | E.LOG.02 | Active | Print Format *Operational Task Record* (Operational Task) |
| `stock_transfer_voucher` | E.LOG.03 | Active | Print Format *Stock Transfer Voucher* (Stock Entry, Material Transfer) |
| `tool_custody_voucher` | — | Planned | No print format shipped yet |
| `goods_receipt_voucher` | E.LOG.04 | Active | Print Format *Goods Receipt Voucher* (Stock Entry, Material Receipt) |
| `material_issue_voucher` | E.LOG.05 | Active | Print Format *Material Issue Voucher* (Stock Entry, Material Issue) |
| `internal_request` | E.LOG.06 | Planned | No print format shipped yet |
| `equipment_register` | E.MNT.01 | Active | Report *Equipment Register* (Fleet Vehicle) |
| `preventive_maintenance_summary` | E.MNT.02 | Active | Report *Preventive Maintenance Summary* (Fleet Maintenance Plan) |
| `maintenance_job_card` | E.MNT.03 | Active | Print Format *Maintenance Job Card* (Maintenance Job Card) |
| `equipment_history` | E.MNT.04 | Active | Report *Equipment History* (Fleet Vehicle) |
| `risk_opportunity_register` | E.MNG.11 | Active | Report *Risk and Opportunity Register* (Risk Opportunity) |
| `quality_kpi_register` | E.MNG.14 | Planned | No print format shipped yet |
| `document_register` | E.MNG.15 | Planned | No print format shipped yet |
| `quality_process_sheet` | E.MNG.13 | Planned | No print format shipped yet |

The registers print through a Report, the vouchers through a Print Format. Both
types resolve the same way: the record type recorded in `target_type` must match
the row, and the target must be a standard, builder-based artifact.

## How a print asks for metadata

Print formats call `sotrama_document_metadata(doc, document_key)` from their footer
or header. Reports call `sotrama_report_document_metadata(report_name, company,
document_key)`. Both helpers return nothing — and the sheet prints without a
reference — when:

- the document key is unknown, or the document is not the expected DocType;
- the Stock Entry purpose does not match the voucher (`Material Receipt`,
  `Material Issue`, `Material Transfer`);
- the user cannot read the document or the company;
- the company has no `Active` row, or the row targets a different DocType or report;
- the target Print Format is not standard, not builder-based, or missing.

Returning nothing is deliberate: a missing or unreadable configuration must never
block printing a voucher, and a foreign company's code must never appear on a sheet.

## Seeding a company

`ensure_print_templates_for_company(company)` appends the rows of
`sotrama/sotrama/print_template_defaults.json` that the company does not have yet,
and never overwrites an existing row. A default marked `Active` whose target does
not exist on the site is inserted as `Planned` so the settings stay honest. The
seeder runs when a Company is created and on the first install or migrate that
touches an existing company, so raising a default to `Active` is a data edit in
the settings, not a code change.
