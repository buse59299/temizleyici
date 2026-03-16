"""
config.py — Software Leftover Cleaner
Global configuration: scan paths, protected paths, and thresholds.

SECURITY NOTE: PROTECTED_PATHS is a hard-coded whitelist. Directories listed
here (and their subtrees) will NEVER be touched, regardless of any other logic.
"""

import os
import platform

PLATFORM: str = platform.system()  # 'Windows', 'Darwin', 'Linux'

# ─── Fuzzy-match threshold (0.0 – 1.0) ───────────────────────────────────────
# A leftover directory whose best similarity score against ALL installed-app
# names stays below this value is considered "orphaned".
# Raise the value for stricter matching (fewer hits, fewer false-positives).
FUZZY_THRESHOLD: float = 0.70

# ─── Log file ─────────────────────────────────────────────────────────────────
LOG_FILE: str = "cleaner_log.txt"

# ─── Hard-coded protected paths (NEVER scan / delete) ─────────────────────────
# These are resolved to absolute paths at runtime so environment-variable
# expansion is honoured correctly on every machine.
_WIN_SYSTEM = os.environ.get("WINDIR", "C:\\Windows")
_WIN_DRIVE  = os.environ.get("SYSTEMDRIVE", "C:")

PROTECTED_PATHS: dict[str, list[str]] = {
    "Windows": [
        _WIN_SYSTEM,
        os.path.join(_WIN_DRIVE, "\\Windows"),
        os.path.join(_WIN_SYSTEM, "System32"),
        os.path.join(_WIN_SYSTEM, "SysWOW64"),
        os.path.join(_WIN_DRIVE, "\\Program Files"),
        os.path.join(_WIN_DRIVE, "\\Program Files (x86)"),
        os.path.join(_WIN_DRIVE, "\\Boot"),
        os.path.join(_WIN_DRIVE, "\\Recovery"),
        os.path.join(_WIN_DRIVE, "\\System Volume Information"),
        os.path.join(_WIN_DRIVE, "\\PerfLogs"),
        # Keep the user-profile root itself; only sub-dirs are scanned
        os.environ.get("USERPROFILE", ""),
    ],
    "Darwin": [
        "/System",
        "/usr",
        "/bin",
        "/sbin",
        "/etc",
        "/var",
        "/private",
        "/Library/System",
        "/Library/Extensions",
        "/Library/CoreMediaIO",
        os.path.expanduser("~/Library/Keychains"),
        os.path.expanduser("~/Library/Safari"),
        os.path.expanduser("~/Library/Mail"),
        os.path.expanduser("~/Library/Messages"),
    ],
    "Linux": [
        "/usr", "/bin", "/sbin", "/etc", "/var", "/lib",
        "/lib64", "/sys", "/proc", "/dev", "/run", "/boot",
        "/root", "/home",
    ],
}

# ─── Directories to scan for leftover candidates ──────────────────────────────
# Only immediate sub-directories of these paths are examined.
def _build_scan_paths() -> list[str]:
    paths: list[str] = []
    if PLATFORM == "Windows":
        candidates = [
            os.environ.get("LOCALAPPDATA", ""),    # %AppData%\Local
            os.environ.get("APPDATA", ""),          # %AppData%\Roaming
            os.environ.get("PROGRAMDATA", os.path.join(_WIN_DRIVE, "\\ProgramData")),
        ]
    elif PLATFORM == "Darwin":
        candidates = [
            os.path.expanduser("~/Library/Application Support"),
            os.path.expanduser("~/Library/Caches"),
            os.path.expanduser("~/Library/Preferences"),
            os.path.expanduser("~/Library/Logs"),
            "/Library/Application Support",
            "/Library/Caches",
        ]
    else:  # Linux
        candidates = [
            os.path.expanduser("~/.config"),
            os.path.expanduser("~/.local/share"),
            os.path.expanduser("~/.cache"),
        ]
    for p in candidates:
        if p and os.path.isdir(p):
            paths.append(p)
    return paths

SCAN_PATHS: list[str] = _build_scan_paths()

# ─── Directory names that are always skipped during scanning ──────────────────
# These are OS / infrastructure directories that are not tied to a single
# third-party application and should never be treated as orphans.
SKIP_DIR_NAMES: frozenset[str] = frozenset({
    # Windows infrastructure
    "packages",
    "windowsapps",
    "assembly",
    "serviceprofiles",
    "systemprofile",
    "networksservice",
    "localservice",
    "wer",          # Windows Error Reporting
    "crashdumps",
    "windowspowershell",
    # Windows Update / Installer caches (never safe to auto-clean)
    "softwareDistribution",
    "softwareDistribution".lower(),
    "package cache",
    # Windows Update Service Orchestrator — internal Windows components
    "usoprivate",
    "usoshared",
    # OpenSSH built-in Windows feature
    "ssh",
    # Windows system profile junction folders (ProgramData / user profile)
    "desktop",
    "start menu",
    "templates",
    "documents",
    "belgeler",     # Turkish locale: 'Documents'
    "my documents",
    "application data",  # legacy junction in ProgramData
    # Generic noise
    "icons",
    "fonts",
    "schemas",
    "shared",
    "common",
    "default",
    "public",
    "all users",
})

# ─── Noise words stripped from app / directory names before comparison ─────────
NOISE_WORDS: frozenset[str] = frozenset({
    "inc", "llc", "ltd", "corp", "corporation", "the",
})
