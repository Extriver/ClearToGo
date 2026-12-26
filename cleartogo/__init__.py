"""ClearToGo - dispatch compliance check.

Decision-support tool for airline flight dispatchers.
NOT an approved operational dispatch release system.
"""

__version__ = "0.2.0"
try:  # installed application: the release version, written by the build (packaging/build.ps1, release workflow)
    from ._build import VERSION as __version__  # type: ignore[no-redef]
except ImportError:
    pass
APP_NAME = "ClearToGo"
APP_TAGLINE = "dispatch compliance check"
APP_SHORT_NAME = "ClearToGo"
ENGINE_VERSION = "phase2-0.2.0 (OM-A draft rules)"
AUTHOR = "Aviv Cohen"  # credit shown in Settings > Application (operator 2026-12-26)

DISCLAIMER = (
    "DECISION-SUPPORT TOOL - NOT AN APPROVED DISPATCH RELEASE SYSTEM. "
    "Rules marked DEMO or PLACEHOLDER are not derived from the approved OM-A "
    "and must not be used operationally."
)
