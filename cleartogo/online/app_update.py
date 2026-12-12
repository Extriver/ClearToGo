"""Application updates from the public releases repository (operator decision 2026-12-04, rule OPR-UPD-001).

The installed application (Velopack installer) asks GitHub at start and every hour, and on 'Check for updates', whether a
newer version is published at RELEASES_REPO. 'Check for updates' installs a newer version at once (operator
2026-12-05, as in the SMS application): a pop-up shows the download, then the application restarts. The request carries no
flight, weather or user data - only the release list of the public repository is read. Running from the source code
(development computer) there is nothing to update: updates come with git.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Any, Callable, Optional

RELEASES_REPO = "https://github.com/Extriver/ClearToGo-releases"
CHECK_EVERY_H = 1  # operator 2026-12-05: every hour (was once a day)


@dataclass
class UpdateCheck:
    installed: bool = False  # running as an installed application (False: from source / portable)
    current: str = ""
    available: str = ""  # newer version, "" = up to date
    error: str = ""
    info: Any = None  # velopack UpdateInfo (to download / apply)

    @property
    def text(self) -> str:
        if not self.installed:
            return "Updates are installed with the installer only (this copy runs from the source code)."
        if self.error:
            return f"Update check failed: {self.error}"
        if self.available:
            return f"Version {self.available} is available (installed: {self.current})."
        return f"Up to date (version {self.current})."


def startup_hook() -> None:
    """Velopack start-up hook: must run before anything else in the installed application (install / update /
    uninstall steps). Does nothing when running from the source code."""
    if not getattr(sys, "frozen", False):
        return
    try:
        import velopack

        from ..shortcuts import create, remove
        # Setup Builder Start menu shortcut (operator 2026-12-12): made on install and on every update (the new
        # version's hook runs, so existing customers get it), removed before uninstall.
        velopack.App().on_after_install_fast_callback(lambda _v: create()) \
            .on_after_update_fast_callback(lambda _v: create()) \
            .on_before_uninstall_fast_callback(lambda _v: remove()).run()
    except Exception:  # noqa: BLE001 - never stop the application for the updater
        pass


def _manager(factory: Optional[Callable] = None):
    if factory is not None:
        return factory()
    import velopack
    return velopack.UpdateManager(velopack.GithubSource(RELEASES_REPO))


def check(factory: Optional[Callable] = None) -> UpdateCheck:
    """Never raises."""
    if factory is None and not getattr(sys, "frozen", False):
        return UpdateCheck()
    try:
        um = _manager(factory)
        out = UpdateCheck(installed=True, current=str(um.get_current_version()))
    except Exception:  # noqa: BLE001 - not installed with the installer (e.g. portable copy)
        return UpdateCheck()
    try:
        info = um.check_for_updates()
    except Exception as exc:  # noqa: BLE001 - no internet, GitHub refused, ...
        out.error = str(exc)[:300] or type(exc).__name__
        return out
    if info is not None:
        out.info = info
        out.available = str(info.TargetFullRelease.Version)
    return out


def download(result: UpdateCheck, progress: Optional[Callable[[int], None]] = None,
             factory: Optional[Callable] = None):
    """Download the update. Returns (manager, error text); error "" = downloaded, ready to install."""
    if not result.installed or result.info is None:
        return None, "No update to install."
    try:
        um = _manager(factory)
        um.download_updates(result.info, progress)
    except Exception as exc:  # noqa: BLE001
        return None, f"The update could not be downloaded: {str(exc)[:300] or type(exc).__name__}"
    return um, ""


def apply_and_restart(manager, result: UpdateCheck) -> str:
    """Install the downloaded update and restart into it. Returns an error text ("" = restarting)."""
    try:
        manager.apply_updates_and_restart(result.info)
    except Exception as exc:  # noqa: BLE001
        return f"The update could not be installed: {str(exc)[:300] or type(exc).__name__}"
    return ""


def download_and_restart(result: UpdateCheck, progress: Optional[Callable[[int], None]] = None,
                         factory: Optional[Callable] = None) -> str:
    """Download the update and restart into it. Returns an error text ("" = the application is restarting)."""
    um, err = download(result, progress, factory)
    return err or apply_and_restart(um, result)
