"""TRACE: Transparent, Reviewable AI Correction of Exams."""

import os
from importlib.metadata import version

__version__: str = os.environ.get("TRACE_VERSION") or version(distribution_name="trace-app")
"""TRACE_VERSION: set in released images, where it can be a test version like 0.2.0-rc.1."""
