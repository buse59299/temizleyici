"""
main.py — Software Leftover Cleaner
Entry point; wires all modules together and handles the CLI argument parsing.

Usage
-----
  python main.py                   # Interactive — dry-run by default
  python main.py --scan-only       # Scan & report only, never asks to delete
  python main.py --delete          # Scan then prompt for deletion
  python main.py --threshold 0.8   # Stricter fuzzy matching (0.0–1.0)
  python main.py --verbose         # Also print DEBUG lines to console
  python main.py --log-file my.log # Custom log file path
"""

import argparse
import sys

from config import FUZZY_THRESHOLD, LOG_FILE, PLATFORM
from app_logger import AppLogger
from scanner import AppScanner
from matcher import OrphanMatcher
from cleaner import Cleaner
from cli import CLI


# ─── Argument parser ──────────────────────────────────────────────────────────

def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cleaner",
        description="Software Leftover Cleaner — find and remove orphaned app files",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes
  Default        : Scan -> dry-run report -> ask user -> delete (if confirmed)
  --scan-only    : Scan -> dry-run report -> exit  (nothing is ever deleted)
  --delete       : Same as default; flag exists for scripting clarity

Examples
  python main.py
  python main.py --scan-only
  python main.py --delete --threshold 0.75 --verbose
  python main.py --delete --log-file C:\\Logs\\cleaner.log
        """,
    )

    parser.add_argument(
        "--scan-only", action="store_true",
        help="Scan and report only - do not delete anything",
    )
    parser.add_argument(
        "--delete", action="store_true",
        help="Enable deletion mode (you will be asked to confirm)",
    )
    parser.add_argument(
        "--threshold", type=float, default=FUZZY_THRESHOLD,
        metavar="N",
        help=(
            f"Fuzzy-match threshold 0.0–1.0 (default: {FUZZY_THRESHOLD}). "
            f"higher = stricter matching, fewer orphans reported."
        ),
    )
    parser.add_argument(
        "--verbose", action="store_true",
        help="Print DEBUG-level log lines to the console",
    )
    parser.add_argument(
        "--log-file", default=LOG_FILE, metavar="PATH",
        help=f"Path to the log file (default: {LOG_FILE})",
    )
    return parser


# ─── Main orchestration ───────────────────────────────────────────────────────

def main() -> int:
    """
    Returns
    -------
    int
        Exit code: 0 = success, 1 = error.
    """
    parser = _build_parser()
    args   = parser.parse_args()

    # Validate threshold
    if not 0.0 <= args.threshold <= 1.0:
        parser.error("--threshold must be a float between 0.0 and 1.0")

    # ── Initialise shared services ────────────────────────────────────────────
    logger = AppLogger(log_file=args.log_file, verbose=args.verbose)
    logger.log_session_start()
    logger.info(f"Platform: {PLATFORM}")
    logger.info(f"Fuzzy threshold: {args.threshold}")

    cli = CLI(logger)
    cli.print_banner()

    cleaner = Cleaner(logger)

    # ── Step 1: Installed applications ───────────────────────────────────────
    cli.print_step(1, "Scanning installed applications...")
    scanner        = AppScanner(logger)
    installed_apps = scanner.get_installed_apps()

    if not installed_apps:
        cli.print_warning(
            "No installed applications found. "
            "On Windows, try running as Administrator for full registry access."
        )
        logger.warning("No installed apps found — results may be unreliable.")

    cli.print_info(f"{len(installed_apps)} installed application(s) detected.")

    # ── Step 2: Leftover candidate directories ────────────────────────────────
    cli.print_step(2, "Scanning for leftover directories...")
    candidates = scanner.get_leftover_candidates()
    cli.print_info(f"{len(candidates)} candidate directories found.")

    if not candidates:
        cli.print_success("No candidate directories to scan. Nothing to do.")
        logger.log_session_end()
        return 0

    # ── Step 3: Fuzzy-match → identify orphans ────────────────────────────────
    cli.print_step(3, "Identifying orphaned directories (fuzzy matching)...")
    matcher = OrphanMatcher(
        installed_apps=installed_apps,
        logger=logger,
        threshold=args.threshold,
    )
    orphans = matcher.find_orphans(candidates)

    if not orphans:
        cli.print_success(
            "No orphaned directories found! Your system looks clean."
        )
        logger.info("No orphans found.")
        logger.log_session_end()
        return 0

    cli.print_info(f"{len(orphans)} orphaned director(y/ies) identified.")

    # ── Step 4: Dry-run report ────────────────────────────────────────────────
    cli.print_step(4, "Generating dry-run report...")
    cleaner.dry_run_report(orphans, cli)

    # ── Step 5: Ask + optionally delete ──────────────────────────────────────
    if args.scan_only:
        cli.print_info("--scan-only mode: no files will be deleted.")
        logger.info("scan-only mode: exiting without deletion.")
        logger.log_session_end()
        return 0

    cli.print_step(5, "Deletion confirmation")

    try:
        confirmed = cli.confirm_deletion()
    except KeyboardInterrupt:
        print()
        confirmed = False

    if confirmed:
        cli.print_step(6, "Cleaning orphaned directories...")
        cleaner.clean(orphans, cli)
        cli.print_success(f"Cleanup complete! Full details saved to: {args.log_file}")
    else:
        cli.print_info("Operation cancelled — no files were deleted.")
        logger.info("User declined deletion.")

    logger.log_session_end()
    return 0


# ─── Entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    sys.exit(main())
