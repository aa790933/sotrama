# Project Instructions

## Tech Stack
- **App**: Sotrama — Algerian company setup + public-works (BTPH) fleet management for ERPNext / Frappe HR (Frappe Framework app, v1.3.6)
- **Language**: Python 3.14 (`requires-python = ">=3.14,<3.15"`)
- **Framework**: Frappe 16.63.0, ERPNext 16.62.0, HRMS 16.60.2 (see `pyproject.toml` `[tool.bench.frappe-dependencies]`)
- **Frontend**: Frappe Desk — per-DocType form scripts under `sotrama/public/js/`, DocType metadata as JSON, print formats and reports as JSON
- **Lint/Build**: ruff (line-length 110, target py314), `compileall`, `python -m build --wheel --no-isolation`
- **CI**: GitHub Actions (ubuntu-latest, Python 3.14, Node 24) — `.github/workflows/ci.yml`

## Code Style
- Ruff config in `pyproject.toml` `[tool.ruff]`; select E/F/I/UP/B/C4/PTH/SIM/T20; ignore E501, B018, T201, PTH118
- Import order: stdlib, then Frappe, then sotrama (ruff I001 — see `permissions.py` history)
- Frappe v16 `msgprint` takes its message positionally, never `message=` keyword (CI-asserted)
- File naming: `snake_case.py` modules, `snake_case.js` form scripts, DocType folders named after the DocType (`fleet_vehicle/`, `maintenance_job_card/`, …)
- DocType JSON must carry a top-level `name` field; print formats require `print_format_builder_beta == 1`, `print_format_builder == 0`, `custom_format == 0`

## Testing
- Python tests: `sotrama/tests/test_*.py` + `sotrama/tests/helpers.py` (Frappe integration-style tests)
- JS tests: `tests/js/test_*.js` — CI runs `node --check` on every `*.js` under `sotrama/`, then executes the three JS test files
- No `package.json` at repo root (bench would auto-run yarn otherwise — CI asserts its absence)

## Build & Run
- Lint: `ruff check sotrama`
- Compile Python: `python -m compileall -q sotrama`
- Build wheel: `python -m build --wheel --no-isolation` (expects one `sotrama-*.whl` in `dist/`)
- Frappe hooks entry point: `sotrama/hooks.py` (app metadata, `doctype_js`, `doc_events`, scheduler, permissions, `override_whitelisted_methods`)
- Version: `sotrama/__init__.py` `__version__ = "1.3.6"` must match CI assertion

## Project Structure
- `sotrama/hooks.py` — framework registration center (DocType JS, doc events, scheduler, permissions, whitelist overrides)
- `sotrama/__init__.py`, `sotrama/designations.py` — app version + 202-title curated French BTPH job-title catalogue
- `sotrama/permissions.py` — fleet company-scoped + driver attachment privacy permissions (large file)
- `sotrama/tp/doctype/*` — 25 TP DocTypes: JSON metadata + `.py` controllers (+ `validation.py`, `settings.py` shared modules)
- `sotrama/tp/print_format/*`, `sotrama/tp/report/*` — JSON print formats and reports
- `sotrama/tp/scheduler/*` — daily expiry / maintenance-due / licence-expiry alerts
- `sotrama/sotrama/doctype/sotrama_settings/` — Sotrama Settings singleton (Algerian company fields, HR designations import)
- `sotrama/setup/` — install/uninstall/company/masters (app lifecycle)
- `sotrama/migrations/` — one-off data migrations (company NIF, fleet docs, masters, security)
- `sotrama/patches/v1_4/`, `v1_5/` — upgrade patches (`post_model_sync` in `patches.txt`, some in `never_skip_patches`)
- `sotrama/fixtures/role_profile.json`, `workflow.json` — synchronized during install/migrate
- `sotrama/locale/fr.po` — French translations (CI translation check is fragile: trailing-newline POT strings)
- `sotrama/public/js/*`, `public/images/` — Desk form scripts + brand assets
- `sotrama/config/desktop.py`, `docs.py` — desktop icons, docs
- `sotrama/dock/sotrama/` — dock entries
- `tests/js/` — JS test suite; `MANIFEST.in`, `README.md`, `license.txt`

## Conventions
- Commits: conventional commits (`fix:`, `ci:`, `test:`, `build:`, `chore:`); recent history on `main`
- Permissions model: company-scoped fleet doctypes require `company` (`reqd: 1`); Workshop role is read-only on most doctypes, write/create/submit on job card, inspection, breakdown; driver personal fields are permlevel 1–3 (HR-only)
- Doc controllers call `validate_company_access(...)` from `sotrama/tp/validation.py`; submitted fleet records cannot be deleted (`prevent_submitted_fleet_record_deletion`)
- Driver files forced to private storage via `overrides/file.py` `DriverPrivateFileMixin` + `extend_doctype_class` hook
- Do not fork/patch Frappe, ERPNext or HRMS core; link to standard records (Company, Employee, Designation, Item, Stock Entry, …)
