"""
app_logger.py — Software Leftover Cleaner
Dual-output logging: every event goes to cleaner_log.txt;
verbose console output is opt-in via the constructor flag.
"""

import logging
from datetime import datetime
from pathlib import Path


class AppLogger:
    """
    Thin wrapper around Python's stdlib logging.

    * File handler  → always active, DEBUG level, timestamped lines.
    * Stream handler → only when verbose=True, INFO level.
    """

    def __init__(self, log_file: str = "cleaner_log.txt", verbose: bool = False) -> None:
        self.log_file = log_file
        self.verbose  = verbose
        self._logger  = logging.getLogger("SoftwareCleaner")
        self._logger.setLevel(logging.DEBUG)

        # Avoid duplicate handlers if the logger is reused (e.g. in tests)
        if not self._logger.handlers:
            self._setup_handlers()

    # ── Internal setup ────────────────────────────────────────────────────────

    def _setup_handlers(self) -> None:
        file_fmt    = logging.Formatter(
            "%(asctime)s [%(levelname)-8s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        console_fmt = logging.Formatter("[%(levelname)-8s] %(message)s")

        # File handler — captures everything
        fh = logging.FileHandler(self.log_file, encoding="utf-8", mode="a")
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(file_fmt)
        self._logger.addHandler(fh)

        # Console handler — only when --verbose is set
        if self.verbose:
            ch = logging.StreamHandler()
            ch.setLevel(logging.DEBUG)
            ch.setFormatter(console_fmt)
            self._logger.addHandler(ch)

    # ── Public API ────────────────────────────────────────────────────────────

    def debug(self, msg: str) -> None:
        self._logger.debug(msg)

    def info(self, msg: str) -> None:
        self._logger.info(msg)

    def warning(self, msg: str) -> None:
        self._logger.warning(msg)

    def error(self, msg: str) -> None:
        self._logger.error(msg)

    # ── Structured event helpers ──────────────────────────────────────────────

    def log_session_start(self) -> None:
        self._logger.info("=" * 60)
        self._logger.info("Software Leftover Cleaner — session started")
        self._logger.info("=" * 60)

    def log_session_end(self) -> None:
        self._logger.info("Session ended.")
        self._logger.info("=" * 60)

    def log_orphan_found(self, path: str, score: float, best_match: str) -> None:
        self._logger.debug(
            f"[ORPHAN  ] {path}  (best match: '{best_match}', score: {score:.2f})"
        )

    def log_matched(self, path: str, app_name: str, score: float) -> None:
        self._logger.debug(
            f"[MATCHED ] {path}  → '{app_name}' (score: {score:.2f})"
        )

    def log_deletion(self, path: str, size_bytes: int, success: bool) -> None:
        status = "DELETED " if success else "FAILED  "
        self._logger.info(
            f"[{status}] {path}  ({AppLogger.fmt_size(size_bytes)})"
        )

    def log_skipped(self, path: str, reason: str) -> None:
        self._logger.info(f"[SKIPPED ] {path}  ({reason})")

    # ── Utility ───────────────────────────────────────────────────────────────

    @staticmethod
    def fmt_size(size_bytes: int) -> str:
        """Human-readable file size string."""
        for unit in ("B", "KB", "MB", "GB"):
            if size_bytes < 1024:
                return f"{size_bytes:.1f} {unit}"
            size_bytes = int(size_bytes / 1024)
        return f"{size_bytes:.1f} TB"
