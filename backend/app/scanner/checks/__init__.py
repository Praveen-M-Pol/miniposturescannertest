"""Check modules.

Every module in this package is imported automatically, so a new check file
(or a new check function in an existing file) is picked up with no edits
anywhere else. Modules whose names start with "_" are skipped.
"""

import importlib
import pkgutil

for _module in pkgutil.iter_modules(__path__):
    if not _module.name.startswith("_"):
        importlib.import_module(f"{__name__}.{_module.name}")
