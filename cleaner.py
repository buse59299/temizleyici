"""
cleaner.py — Software Leftover Cleaner

Cleaner class responsibilities
  1. get_dir_size(path)        — recursively calculate directory size in bytes.
  2. populate_sizes(orphans)   — attach size_bytes to each OrphanResult in-place.
  3. dry_run_report(orphans)   — print a formatted table (no deletions).
  4. clean(orphans, cli)       — delete each orphan after re-confirming safety.

Safety guarantees
  • Every path is re-checked against PROTECTED_PATHS immediately before deletion.
  • Only directories that sit inside one of the configured SCAN_PATHS are touched.
  • Symbolic links are never followed or deleted as directories.
  • Read-only files inside a tree are chmod'd before removal so rmtree succeeds
    on Windows; the chmod is scoped to the removal call only.
"""

import os
import shutil
import stat
from typing import TYPE_CHECKING

from app_logger import AppLogger
from config import PLATFORM, SCAN_PATHS, PROTECTED_PATHS
from matcher import OrphanResult

if TYPE_CHECKING:
    from cli import CLI


class Cleaner:
    """Safe wrapper around directory size queries and deletion."""

    def __init__(self, logger: AppLogger) -> None:
        self.logger        = logger
        self._scan_roots   = self._abs_lower_list(SCAN_PATHS)
        self._prot_roots   = self._abs_lower_list(
            [p for p in PROTECTED_PATHS.get(PLATFORM, []) if p]
        )

    # ══════════════════════════════════════════════════════════════════════════
    #  Size calculation
    # ══════════════════════════════════════════════════════════════════════════

    @staticmethod
    def get_dir_size(path: str) -> int:
        """
        Walk *path* recursively and sum the sizes of all regular files.
        Symbolic links are skipped.  Permission errors are silently ignored
        so a partial result is returned rather than raising an exception.
        """
        total = 0
        try:
            for dirpath, _dirs, filenames in os.walk(path):
                for fname in filenames:
                    fpath = os.path.join(dirpath, fname)
                    try:
                        if not os.path.islink(fpath):
                            total += os.path.getsize(fpath)
                    except OSError:
                        pass
        except OSError:
            pass
        return total

    def populate_sizes(self, orphans: list[OrphanResult]) -> None:
        """Fill in size_bytes for every OrphanResult (mutates list in-place)."""
        for orphan in orphans:
            orphan.size_bytes = self.get_dir_size(orphan.path)

    # ══════════════════════════════════════════════════════════════════════════
    #  Dry-run report
    # ══════════════════════════════════════════════════════════════════════════

    def dry_run_report(self, orphans: list[OrphanResult], cli: "CLI") -> None:
        """
        Print a formatted table of what *would* be deleted and log the totals.
        Does not modify the file system.
        """
        self.populate_sizes(orphans)

        total_bytes = sum(o.size_bytes for o in orphans)

        cli.print_dry_run_header()
        cli.print_orphan_table(orphans)
        cli.print_totals(len(orphans), total_bytes)

        self.logger.info(
            f"Dry-run report: {len(orphans)} orphan(s), "
            f"total size {AppLogger.fmt_size(total_bytes)}"
        )

    # ══════════════════════════════════════════════════════════════════════════
    #  Actual deletion
    # ══════════════════════════════════════════════════════════════════════════

    def clean(self, orphans: list[OrphanResult], cli: "CLI") -> None:
        """
        Delete every orphan directory after a final safety check.

        For each directory:
          1. Verify it still exists.
          2. Verify it is inside a scan path and not protected.
          3. Verify it is not a symlink.
          4. Call shutil.rmtree with an error handler that removes read-only flags.
        """
        deleted_count = 0
        deleted_bytes = 0
        failed_count  = 0

        for orphan in orphans:
            path = orphan.path

            # ── Pre-deletion safety checks ────────────────────────────────────
            if not os.path.exists(path):
                self.logger.warning(f"Path no longer exists, skipping: {path}")
                cli.print_warning(f"  [SKIP] No longer exists: {path}")
                continue

            if os.path.islink(path):
                self.logger.log_skipped(path, "symlink — never removed")
                cli.print_warning(f"  [SKIP] Symlink: {path}")
                continue

            if self._is_protected(path):
                self.logger.log_skipped(path, "protected path")
                cli.print_warning(f"  [SKIP] Protected: {path}")
                continue

            if not self._is_in_scan_path(path):
                self.logger.log_skipped(path, "outside scan paths")
                cli.print_warning(f"  [SKIP] Outside scan scope: {path}")
                continue

            # ── Delete ────────────────────────────────────────────────────────
            size = orphan.size_bytes or self.get_dir_size(path)
            try:
                shutil.rmtree(path, onerror=Cleaner._handle_readonly)
                self.logger.log_deletion(path, size, success=True)
                cli.print_deleted(path, size)
                deleted_count += 1
                deleted_bytes += size
            except Exception as exc:
                self.logger.log_deletion(path, size, success=False)
                self.logger.error(f"rmtree failed for '{path}': {exc}")
                cli.print_error(f"  [FAIL] {path}: {exc}")
                failed_count += 1

        # ── Summary ───────────────────────────────────────────────────────────
        cli.print_clean_summary(deleted_count, deleted_bytes, failed_count)
        self.logger.info(
            f"Cleanup done: {deleted_count} deleted "
            f"({AppLogger.fmt_size(deleted_bytes)}), {failed_count} failed."
        )

    # ══════════════════════════════════════════════════════════════════════════
    #  Internal helpers
    # ══════════════════════════════════════════════════════════════════════════

    def _is_protected(self, path: str) -> bool:
        """True if *path* equals or is a descendant of any protected root."""
        try:
            abs_path = os.path.abspath(path).lower()
        except Exception:
            return True  # fail-safe
        for root in self._prot_roots:
            if root and (abs_path == root or abs_path.startswith(root + os.sep)):
                return True
        return False

    def _is_in_scan_path(self, path: str) -> bool:
        """True if *path* is an immediate child of one of the configured scan paths."""
        try:
            abs_path = os.path.abspath(path).lower()
        except Exception:
            return False
        for root in self._scan_roots:
            if root and abs_path.startswith(root + os.sep):
                # Ensure it is directly under root (not nested deeper)
                remainder = abs_path[len(root) + 1:]
                if os.sep not in remainder:
                    return True
        return False

    @staticmethod
    def _handle_readonly(func, path: str, _exc_info) -> None:
        """
        onerror callback for shutil.rmtree.
        Clears the read-only flag and retries the failed operation.
        This is needed on Windows where installers mark files read-only.
        """
        try:
            os.chmod(path, stat.S_IWRITE)
            func(path)
        except Exception:
            pass  # If retry fails the outer try/except in clean() will handle it

    @staticmethod
    def _abs_lower_list(paths: list[str]) -> list[str]:
        result: list[str] = []
        for p in paths:
            if p:
                try:
                    result.append(os.path.abspath(p).lower())
                except Exception:
                    pass
        return result
