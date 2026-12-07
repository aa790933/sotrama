"""Centralized role and permission constants for Sotrama."""

# Application roles used for access control
APP_ROLES = {
    "System Manager",
    "Fleet Manager",
    "Workshop",
    "HR Manager",
    "Accounts Manager",
}

# Roles with access to HR file attachments
HR_FILE_ROLES = {"System Manager", "HR Manager"}

# Roles with unrestricted access to Sotrama (Administrator + System Manager)
SYSTEM_ROLES = {"Administrator", "System Manager"}

# Fleet Manager roles (subset of APP_ROLES for fleet operations)
FLEET_ROLES = {"Fleet Manager", "Workshop", "Driver"}

# Roles created during installation
INSTALL_ROLES = (
    "Fleet Manager",
    "Workshop",
    "Driver",
    "Sotrama Requester",
    "Sotrama Hierarchical Approver",
    "Sotrama Request Processor",
    "Sotrama General Manager",
)

# Role used for Sotrama Settings access
SOTRAMA_SETTINGS_ROLES = ["System Manager", "HR Manager"]

# Role used for Driver Employee link changes
DRIVER_EMPLOYEE_ROLES = ["System Manager", "HR Manager"]
