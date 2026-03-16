"""
cli.py — Software Leftover Cleaner

CLI class — all user-facing console output is centralised here.

Color support is provided by colorama when it is installed; if colorama is
absent the tool degrades gracefully to plain monochrome text.
"""

import sys
from app_logger import AppLogger

# ─── Optional colorama import ─────────────────────────────────────────────────
try:
    from colorama import init as _colorama_init, Fore, Style
    _colorama_init(autoreset=True)
    _HAS_COLOR = True
except ImportError:
    _HAS_COLOR = False

    class _Passthrough:          # type: ignore[override]
        """Dummy replacement so color codes evaluate to empty strings."""
        def __getattr__(self, _name: str) -> str:
            return ""

    Fore  = _Passthrough()       # type: ignore[assignment]
    Style = _Passthrough()       # type: ignore[assignment]


# ─── Colour helpers ───────────────────────────────────────────────────────────

def _c(color_attr: str, text: str) -> str:
    """Wrap *text* in a colour code (no-op if colorama is unavailable)."""
    return f"{color_attr}{text}{Style.RESET_ALL}"


# ─── CLI class ────────────────────────────────────────────────────────────────

class CLI:
    """
    Formats and prints all console output for Software Leftover Cleaner.
    Keeps presentation completely separate from business logic.
    """

    # Column widths for the orphan table
    _COL_DIR   = 38
    _COL_PATH  = 52
    _COL_SIZE  = 10
    _COL_SCORE = 8

    def __init__(self, logger: AppLogger) -> None:
        self.logger = logger

    # ── Banner ────────────────────────────────────────────────────────────────

    def print_banner(self) -> None:
        banner = r"""
  ____  _                           _____ _
 / ___|| | ___  __ _ _ __   ___ _ _/ ____| | ___  __ _ _ __   ___ _ __
 \___ \| |/ _ \/ _` | '_ \ / _ \ '__| |    | |/ _ \/ _` | '_ \ / _ \ '__|
  ___) | |  __/ (_| | | | |  __/ |  | |____| |  __/ (_| | | | |  __/ |
 |____/|_|\___|\__,_|_| |_|\___|_|   \_____|_|\___|\__,_|_| |_|\___|_|
        """
        print(_c(Fore.CYAN, banner))
        print(_c(Fore.CYAN, "  Software Leftover Cleaner  |  github.com/copilot"))
        print(_c(Fore.CYAN, "  Safely removes orphaned files left by uninstalled apps"))
        print()

    # ── Step indicators ───────────────────────────────────────────────────────

    def print_step(self, number: int, message: str) -> None:
        label = _c(Fore.YELLOW, f"[{number}]")
        print(f"\n{label} {_c(Style.BRIGHT, message)}")

    # ── Informational lines ───────────────────────────────────────────────────

    def print_info(self, message: str) -> None:
        print(f"    {_c(Fore.CYAN, '->')} {message}")

    def print_success(self, message: str) -> None:
        print(f"\n    {_c(Fore.GREEN, '[OK]')} {_c(Fore.GREEN, message)}")

    def print_warning(self, message: str) -> None:
        print(f"    {_c(Fore.YELLOW, '[!]')} {message}")

    def print_error(self, message: str) -> None:
        print(f"    {_c(Fore.RED, '[!!]')} {message}", file=sys.stderr)

    # ── Dry-run table ─────────────────────────────────────────────────────────

    def print_dry_run_header(self) -> None:
        print()
        print(_c(Fore.YELLOW,
                 "  +------ DRY-RUN REPORT: orphaned directories found ------+"))
        print()

        header = (
            f"  {'Directory':<{self._COL_DIR}}"
            f"{'Size':>{self._COL_SIZE}}"
            f"  {'Score':>{self._COL_SCORE}}"
            f"  Best Match"
        )
        print(_c(Style.BRIGHT, header))
        print("  " + "-" * (len(header) - 2))

    def print_orphan_table(self, orphans) -> None:
        """
        Print one row per OrphanResult.
        orphans is list[OrphanResult] from matcher.py.
        """
        from app_logger import AppLogger  # local import avoids circular dep

        for orphan in orphans:
            dir_col   = orphan.dir_name[:self._COL_DIR - 1]
            size_col  = AppLogger.fmt_size(orphan.size_bytes)
            score_col = f"{orphan.match_score:.2f}"
            match_col = (orphan.best_match or "-")[:40]

            row = (
                f"  {_c(Fore.RED, f'{dir_col:<{self._COL_DIR}}')}"
                f"{size_col:>{self._COL_SIZE}}"
                f"  {score_col:>{self._COL_SCORE}}"
                f"  {_c(Fore.WHITE, match_col)}"
            )
            print(row)

            # Print the full path on a second indented line (dimmed)
            path_display = orphan.path
            if len(path_display) > 72:
                path_display = "..." + path_display[-69:]
            print(f"  {_c(Fore.WHITE, '    ' + path_display)}")

    def print_totals(self, count: int, total_bytes: int) -> None:
        from app_logger import AppLogger

        print()
        print(_c(Style.BRIGHT,
                 f"  Total: {count} orphaned director{'y' if count == 1 else 'ies'}, "
                 f"{AppLogger.fmt_size(total_bytes)} recoverable space"))
        print()

    # ── Deletion output ───────────────────────────────────────────────────────

    def print_deleted(self, path: str, size_bytes: int) -> None:
        from app_logger import AppLogger
        size_str = AppLogger.fmt_size(size_bytes)
        print(f"  {_c(Fore.GREEN, '[OK] DELETED')}  {path}  ({size_str})")

    def print_clean_summary(
        self, deleted: int, deleted_bytes: int, failed: int
    ) -> None:
        from app_logger import AppLogger

        print()
        if deleted:
            print(_c(Fore.GREEN,
                     f"  [OK] {deleted} director{'y' if deleted == 1 else 'ies'} deleted "
                     f"({AppLogger.fmt_size(deleted_bytes)} freed)"))
        if failed:
            print(_c(Fore.RED, f"  [!!] {failed} deletion(s) failed -- see cleaner_log.txt"))
        print()

    # ── User prompt ───────────────────────────────────────────────────────────

    def confirm_deletion(self) -> bool:
        """
        Ask the user for explicit confirmation before any deletion.
        Only the Turkish/English 'E' or 'Y' answers (case-insensitive) proceed;
        everything else is treated as "no".
        Returns True  → delete
                False → abort
        """
        print(_c(Fore.YELLOW,
                 "  +====================================================+"))
        print(_c(Fore.YELLOW,
                 "  |  [!] Bu islem geri alinamaz / This cannot be undone |"))
        print(_c(Fore.YELLOW,
                 "  +====================================================+"))
        print()

        try:
            answer = input(
                _c(Fore.YELLOW,
                   "  Bulunan tum kalintilari silmek istiyor musunuz? "
                   "[E/Y = evet/yes, diger = hayir/no]: ")
            ).strip().upper()
        except (EOFError, KeyboardInterrupt):
            print()
            return False

        return answer in {"E", "Y", "EVET", "YES"}
