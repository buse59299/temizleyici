"""
scanner.py — Software Leftover Cleaner

AppScanner  — discovers installed applications (Windows Registry / macOS
              /Applications / Linux package manager).
            — enumerates leftover-candidate directories in the configured
              scan paths.

Platform support
  Windows : winreg  (stdlib)
  macOS   : /Applications  (filesystem)
  Linux   : dpkg / rpm  (subprocess)
"""

import os
import subprocess
import sys
from typing import Optional

from app_logger import AppLogger
from config import PLATFORM, SCAN_PATHS, PROTECTED_PATHS, SKIP_DIR_NAMES


class AppScanner:
    """Discover installed apps and candidate leftover directories."""

    def __init__(self, logger: AppLogger) -> None:
        self.logger = logger

    # ══════════════════════════════════════════════════════════════════════════
    #  Public API
    # ══════════════════════════════════════════════════════════════════════════

    def get_installed_apps(self) -> list[str]:
        """Return a sorted, de-duplicated list of installed application names."""
        if PLATFORM == "Windows":
            apps = self._scan_registry_windows()
        elif PLATFORM == "Darwin":
            apps = self._scan_applications_macos()
        else:
            apps = self._scan_package_manager_linux()

        unique = sorted({a.strip() for a in apps if a and a.strip()})
        self.logger.info(f"Installed apps detected: {len(unique)}")
        return unique

    def get_leftover_candidates(self) -> list[str]:
        """
        Return absolute paths to immediate sub-directories of every scan path.
        Only directories are returned; symlinks are excluded.
        Protected and skip-listed names are silently ignored.
        """
        candidates: list[str] = []
        protected_roots = self._protected_abs_paths()

        for scan_dir in SCAN_PATHS:
            if not os.path.isdir(scan_dir):
                self.logger.debug(f"Scan path missing, skipping: {scan_dir}")
                continue

            self.logger.debug(f"Scanning: {scan_dir}")
            try:
                for entry in os.scandir(scan_dir):
                    # Only real directories — skip files AND symlinks/junctions
                    if not entry.is_dir(follow_symlinks=False):
                        continue
                    if entry.is_symlink() or os.path.islink(entry.path):
                        self.logger.debug(f"Skipping symlink/junction: {entry.path}")
                        continue
                    if entry.name.startswith("."):
                        continue
                    if entry.name.lower() in SKIP_DIR_NAMES:
                        self.logger.debug(f"Skip-listed dir: {entry.path}")
                        continue
                    if self._is_protected(entry.path, protected_roots):
                        self.logger.debug(f"Protected, skipping: {entry.path}")
                        continue

                    candidates.append(entry.path)
                    self.logger.debug(f"Candidate: {entry.path}")

            except PermissionError as exc:
                self.logger.warning(f"Permission denied reading {scan_dir}: {exc}")
            except OSError as exc:
                self.logger.warning(f"OS error while scanning {scan_dir}: {exc}")

        self.logger.info(f"Leftover candidates found: {len(candidates)}")
        return candidates

    # ══════════════════════════════════════════════════════════════════════════
    #  Windows — Registry scan
    # ══════════════════════════════════════════════════════════════════════════

    def _scan_registry_windows(self) -> list[str]:
        """
        Read DisplayName from all three standard Uninstall registry hives.
        Returns a list of raw display-name strings.
        """
        try:
            import winreg
        except ImportError:
            self.logger.error("winreg unavailable — not running on Windows.")
            return []

        REGISTRY_PATHS = [
            (winreg.HKEY_LOCAL_MACHINE,
             r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE,
             r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_CURRENT_USER,
             r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        ]

        app_names: set[str] = set()

        for hive, reg_path in REGISTRY_PATHS:
            try:
                with winreg.OpenKey(hive, reg_path) as parent_key:
                    index = 0
                    while True:
                        try:
                            subkey_name = winreg.EnumKey(parent_key, index)
                            with winreg.OpenKey(parent_key, subkey_name) as subkey:
                                try:
                                    name, _ = winreg.QueryValueEx(subkey, "DisplayName")
                                    if name and name.strip():
                                        app_names.add(name.strip())
                                except (FileNotFoundError, OSError):
                                    pass  # Key has no DisplayName — skip
                            index += 1
                        except OSError:
                            break  # No more subkeys
            except PermissionError as exc:
                self.logger.warning(f"Permission denied reading registry path {reg_path}: {exc}")
            except OSError as exc:
                self.logger.warning(f"Could not open registry path {reg_path}: {exc}")

        self.logger.debug(f"Registry scan complete: {len(app_names)} apps")
        return list(app_names)

    # ══════════════════════════════════════════════════════════════════════════
    #  macOS — /Applications scan
    # ══════════════════════════════════════════════════════════════════════════

    def _scan_applications_macos(self) -> list[str]:
        """List .app bundles from /Applications and ~/Applications."""
        app_names: list[str] = []
        search_dirs = ["/Applications", os.path.expanduser("~/Applications")]

        for app_dir in search_dirs:
            if not os.path.isdir(app_dir):
                continue
            try:
                for item in os.listdir(app_dir):
                    if item.endswith(".app"):
                        app_names.append(item[:-4])  # Strip '.app'
            except PermissionError as exc:
                self.logger.warning(f"Permission denied reading {app_dir}: {exc}")

        self.logger.debug(f"macOS app scan: {len(app_names)} apps found")
        return app_names

    # ══════════════════════════════════════════════════════════════════════════
    #  Linux — Package manager
    # ══════════════════════════════════════════════════════════════════════════

    def _scan_package_manager_linux(self) -> list[str]:
        """Try dpkg then rpm to gather installed package names."""
        package_names: list[str] = []

        # Debian / Ubuntu — dpkg
        try:
            result = subprocess.run(
                ["dpkg", "--get-selections"],
                capture_output=True, text=True, timeout=30
            )
            for line in result.stdout.splitlines():
                parts = line.split()
                if len(parts) >= 2 and parts[1] == "install":
                    package_names.append(parts[0])
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

        # RHEL / Fedora — rpm
        if not package_names:
            try:
                result = subprocess.run(
                    ["rpm", "-qa", "--qf", "%{NAME}\n"],
                    capture_output=True, text=True, timeout=30
                )
                package_names.extend(
                    line for line in result.stdout.splitlines() if line
                )
            except (FileNotFoundError, subprocess.TimeoutExpired):
                pass

        self.logger.debug(f"Linux package scan: {len(package_names)} packages found")
        return list(set(package_names))

    # ══════════════════════════════════════════════════════════════════════════
    #  Internal helpers
    # ══════════════════════════════════════════════════════════════════════════

    @staticmethod
    def _protected_abs_paths() -> list[str]:
        """Return the list of protected paths resolved to absolute, lower-case strings."""
        raw = PROTECTED_PATHS.get(PLATFORM, [])
        result: list[str] = []
        for p in raw:
            if p:
                try:
                    result.append(os.path.abspath(p).lower())
                except Exception:
                    pass
        return result

    @staticmethod
    def _is_protected(path: str, protected_roots: list[str]) -> bool:
        """Return True if *path* is equal to or a child of any protected root."""
        try:
            abs_path = os.path.abspath(path).lower()
        except Exception:
            return True  # Fail-safe: treat as protected

        for root in protected_roots:
            if root and (abs_path == root or abs_path.startswith(root + os.sep)):
                return True
        return False
