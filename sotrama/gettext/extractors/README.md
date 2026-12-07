# Gettext extractors

Extractors should run on source files only.
They should not depend on an active web server or database connection.

The modules here are registered in the app's `babel_extractors.csv` and are
imported by `frappe.gettext.translate` when `bench generate-pot-file` runs.
