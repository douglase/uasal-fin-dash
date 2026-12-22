# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""finrep: NF 533-traceable monthly cost reports for instrument projects."""

from importlib import metadata as _metadata

try:
    __version__ = _metadata.version("finrep")
except _metadata.PackageNotFoundError:  # run from a PYTHONPATH without being installed
    __version__ = "unknown"
