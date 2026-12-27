"""Every vendor's component operations in one table. Names are unique across vendors."""

from . import commvault_admin, veeam_admin

CONFIRMED = veeam_admin.CONFIRMED
OPERATIONS = {**veeam_admin.OPERATIONS, **commvault_admin.OPERATIONS}
DISRUPTIVE = (*veeam_admin.DISRUPTIVE, *commvault_admin.DISRUPTIVE)
PERMISSION = {**veeam_admin.PERMISSION, **commvault_admin.PERMISSION}
MODE = {**veeam_admin.MODE, **commvault_admin.MODE}
WITH_REQUEST = ("instant_recovery", *commvault_admin.CONFIGURES, "cv_aux_copy")  # operations that carry what was asked for
