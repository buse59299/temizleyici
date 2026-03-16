"""
gui.py - Software Leftover Cleaner
Tkinter tabanli grafik arayuz.
Calistirmak icin: python gui.py
"""

import threading
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
import sys
import os

from config import LOG_FILE, FUZZY_THRESHOLD
from app_logger import AppLogger
from scanner import AppScanner
from matcher import OrphanMatcher
from cleaner import Cleaner


# ─── Renk paleti ──────────────────────────────────────────────────────────────
BG           = "#1e1e2e"
BG_PANEL     = "#2a2a3e"
BG_ROW_ODD   = "#252535"
BG_ROW_EVEN  = "#1e1e2e"
ACCENT       = "#7c6af7"
ACCENT_DARK  = "#5a4fd4"
TEXT         = "#cdd6f4"
TEXT_DIM     = "#6c7086"
GREEN        = "#a6e3a1"
RED          = "#f38ba8"
YELLOW       = "#f9e2af"
CYAN         = "#89dceb"
FONT_MAIN    = ("Segoe UI", 10)
FONT_BOLD    = ("Segoe UI", 10, "bold")
FONT_TITLE   = ("Segoe UI", 14, "bold")
FONT_MONO    = ("Consolas", 9)


class CleanerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Software Leftover Cleaner")
        self.geometry("1000x680")
        self.minsize(820, 540)
        self.configure(bg=BG)
        self.resizable(True, True)

        # state
        self.orphans        = []
        self.check_vars     = []
        self.scan_running   = False
        self.logger         = AppLogger(log_file=LOG_FILE, verbose=False)

        self._build_ui()
        self._log("Hosgeldiniz! 'Tara' butonuna basarak baslayabilirsiniz.", color=CYAN)

    # ══════════════════════════════════════════════════════════════════════════
    #  UI construction
    # ══════════════════════════════════════════════════════════════════════════

    def _build_ui(self):
        # ── Top bar ──────────────────────────────────────────────────────────
        top = tk.Frame(self, bg=BG_PANEL, pady=10)
        top.pack(fill="x")

        tk.Label(top, text="  Software Leftover Cleaner",
                 bg=BG_PANEL, fg=ACCENT, font=FONT_TITLE).pack(side="left", padx=10)

        tk.Label(top, text="Kurulu olmayan uygulamalarin kalintilarini bulur ve temizler.",
                 bg=BG_PANEL, fg=TEXT_DIM, font=FONT_MAIN).pack(side="left", padx=4)

        # Threshold spinbox
        tk.Label(top, text="Esik:", bg=BG_PANEL, fg=TEXT_DIM, font=FONT_MAIN
                 ).pack(side="right", padx=(0, 4))
        self.threshold_var = tk.DoubleVar(value=FUZZY_THRESHOLD)
        sp = tk.Spinbox(top, from_=0.40, to=0.95, increment=0.05,
                        textvariable=self.threshold_var, width=5,
                        format="%.2f", font=FONT_MAIN,
                        bg=BG_PANEL, fg=TEXT, insertbackground=TEXT,
                        buttonbackground=BG_PANEL, relief="flat")
        sp.pack(side="right", padx=(0, 12))
        tk.Label(top, text="Eslesme esigi:", bg=BG_PANEL, fg=TEXT_DIM, font=FONT_MAIN
                 ).pack(side="right", padx=(0, 2))

        # ── Button bar ───────────────────────────────────────────────────────
        btn_bar = tk.Frame(self, bg=BG, pady=8)
        btn_bar.pack(fill="x", padx=14)

        self.btn_scan = self._btn(btn_bar, "  Tara", self._start_scan, ACCENT)
        self.btn_scan.pack(side="left", padx=(0, 8))

        self.btn_select_all = self._btn(btn_bar, "Tumunu Sec", self._select_all, BG_PANEL)
        self.btn_select_all.pack(side="left", padx=(0, 4))
        self.btn_deselect = self._btn(btn_bar, "Secimi Kaldir", self._deselect_all, BG_PANEL)
        self.btn_deselect.pack(side="left", padx=(0, 12))

        self.btn_delete = self._btn(btn_bar, "  Secilenleri Sil", self._confirm_delete, RED)
        self.btn_delete.pack(side="left")
        self.btn_delete.config(state="disabled")

        # Progress bar
        self.progress = ttk.Progressbar(btn_bar, mode="indeterminate", length=160)
        self.progress.pack(side="right", padx=8)

        self.status_lbl = tk.Label(btn_bar, text="Hazir", bg=BG, fg=TEXT_DIM, font=FONT_MAIN)
        self.status_lbl.pack(side="right", padx=4)

        # ── Main area: table + log ────────────────────────────────────────────
        paned = tk.PanedWindow(self, orient="vertical", bg=BG,
                               sashrelief="flat", sashwidth=6)
        paned.pack(fill="both", expand=True, padx=14, pady=(0, 8))

        # Table frame
        tbl_frame = tk.Frame(paned, bg=BG)
        paned.add(tbl_frame, minsize=200)

        # Summary label
        self.summary_lbl = tk.Label(tbl_frame,
                                    text="Tarama yapilmadi.",
                                    bg=BG, fg=TEXT_DIM, font=FONT_MAIN, anchor="w")
        self.summary_lbl.pack(fill="x", pady=(0, 4))

        # Canvas + scrollbar for checkboxes
        canvas_frame = tk.Frame(tbl_frame, bg=BG)
        canvas_frame.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(canvas_frame, bg=BG, highlightthickness=0)
        vsb = ttk.Scrollbar(canvas_frame, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.table_frame = tk.Frame(self.canvas, bg=BG)
        self._canvas_win = self.canvas.create_window((0, 0), window=self.table_frame,
                                                      anchor="nw")
        self.table_frame.bind("<Configure>", self._on_frame_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)

        # Table header
        self._build_table_header()

        # Log area
        log_frame = tk.Frame(paned, bg=BG)
        paned.add(log_frame, minsize=100)

        tk.Label(log_frame, text="Log", bg=BG, fg=TEXT_DIM, font=FONT_BOLD,
                 anchor="w").pack(fill="x")

        self.log_box = scrolledtext.ScrolledText(
            log_frame, bg=BG_PANEL, fg=TEXT_DIM, font=FONT_MONO,
            relief="flat", bd=0, state="disabled", height=7, wrap="none"
        )
        self.log_box.pack(fill="both", expand=True)
        self.log_box.tag_config("green",  foreground=GREEN)
        self.log_box.tag_config("red",    foreground=RED)
        self.log_box.tag_config("yellow", foreground=YELLOW)
        self.log_box.tag_config("cyan",   foreground=CYAN)
        self.log_box.tag_config("dim",    foreground=TEXT_DIM)

    def _build_table_header(self):
        cols = [
            ("", 3),
            ("Dizin Adi", 26),
            ("Boyut", 10),
            ("Skor", 7),
            ("En Yakin Esleme", 24),
            ("Tam Yol", 40),
        ]
        hdr = tk.Frame(self.table_frame, bg=BG_PANEL)
        hdr.pack(fill="x")
        for (txt, w) in cols:
            tk.Label(hdr, text=txt, bg=BG_PANEL, fg=TEXT_DIM,
                     font=FONT_BOLD, width=w, anchor="w").pack(side="left", padx=2)

    # ══════════════════════════════════════════════════════════════════════════
    #  Widget helpers
    # ══════════════════════════════════════════════════════════════════════════

    def _btn(self, parent, text, cmd, color):
        b = tk.Button(parent, text=text, command=cmd,
                      bg=color, fg="white" if color not in (BG_PANEL,) else TEXT,
                      activebackground=ACCENT_DARK, activeforeground="white",
                      font=FONT_BOLD, relief="flat", padx=14, pady=6,
                      cursor="hand2")
        return b

    def _on_frame_configure(self, _event):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self.canvas.itemconfig(self._canvas_win, width=event.width)

    def _on_mousewheel(self, event):
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    # ══════════════════════════════════════════════════════════════════════════
    #  Logging
    # ══════════════════════════════════════════════════════════════════════════

    def _log(self, msg: str, color: str = TEXT):
        self.log_box.configure(state="normal")
        tag = {GREEN: "green", RED: "red", YELLOW: "yellow",
               CYAN: "cyan", TEXT_DIM: "dim"}.get(color, "")
        self.log_box.insert("end", msg + "\n", tag)
        self.log_box.yview("end")
        self.log_box.configure(state="disabled")

    # ══════════════════════════════════════════════════════════════════════════
    #  Scan logic
    # ══════════════════════════════════════════════════════════════════════════

    def _start_scan(self):
        if self.scan_running:
            return
        self.scan_running = True
        self.btn_scan.config(state="disabled")
        self.btn_delete.config(state="disabled")
        self._clear_table()
        self.progress.start(10)
        self._set_status("Taraniyor...")
        self._log("--- Tarama baslatildi ---", color=CYAN)
        threading.Thread(target=self._do_scan, daemon=True).start()

    def _do_scan(self):
        try:
            threshold = float(self.threshold_var.get())
            logger    = AppLogger(log_file=LOG_FILE, verbose=False)

            self._log(f"Kurulu uygulamalar aliniyor...", color=TEXT_DIM)
            scanner     = AppScanner(logger)
            apps        = scanner.get_installed_apps()
            self._log(f"  {len(apps)} uygulama bulundu.", color=GREEN)

            self._log("Kalan dizinler taraniyor...", color=TEXT_DIM)
            candidates  = scanner.get_leftover_candidates()
            self._log(f"  {len(candidates)} aday dizin tespit edildi.", color=TEXT_DIM)

            self._log("Fuzzy matching yurutUlUyor...", color=TEXT_DIM)
            matcher     = OrphanMatcher(apps, logger, threshold=threshold)
            orphans     = matcher.find_orphans(candidates)

            # populate sizes
            cleaner = Cleaner(logger)
            cleaner.populate_sizes(orphans)

            self.orphans = orphans
            self.after(0, self._scan_done)
        except Exception as exc:
            self.after(0, lambda: self._scan_error(str(exc)))

    def _scan_done(self):
        self.progress.stop()
        self.scan_running = False
        self.btn_scan.config(state="normal")

        n = len(self.orphans)
        total = sum(o.size_bytes for o in self.orphans)
        size_str = AppLogger.fmt_size(total)

        if n == 0:
            self._set_status("Temiz! Kalinti bulunamadi.")
            self._log("Hic kalinti bulunamadi. Sisteminiz temiz!", color=GREEN)
            self.summary_lbl.config(text="Kalinti bulunamadi. Sisteminiz temiz!")
            return

        self.summary_lbl.config(
            text=f"{n} kalinti dizin bulundu  |  Toplam kurtarilabilir alan: {size_str}",
            fg=YELLOW
        )
        self._set_status(f"{n} kalinti bulundu ({size_str})")
        self._log(f"{n} kalinti dizin bulundu — toplam {size_str}", color=YELLOW)
        self._populate_table()
        self.btn_delete.config(state="normal")

    def _scan_error(self, msg):
        self.progress.stop()
        self.scan_running = False
        self.btn_scan.config(state="normal")
        self._log(f"HATA: {msg}", color=RED)
        self._set_status("Hata olustu!")

    # ══════════════════════════════════════════════════════════════════════════
    #  Table population
    # ══════════════════════════════════════════════════════════════════════════

    def _clear_table(self):
        for widget in self.table_frame.winfo_children():
            if isinstance(widget, tk.Frame) and widget != self.table_frame:
                widget.destroy()
        # re-add header row
        for widget in self.table_frame.winfo_children():
            widget.destroy()
        self._build_table_header()
        self.check_vars.clear()
        self.orphans = []

    def _populate_table(self):
        self.check_vars.clear()
        for i, orphan in enumerate(self.orphans):
            var = tk.BooleanVar(value=True)
            self.check_vars.append(var)

            bg = BG_ROW_ODD if i % 2 == 0 else BG_ROW_EVEN
            row = tk.Frame(self.table_frame, bg=bg)
            row.pack(fill="x")

            # Checkbox
            cb = tk.Checkbutton(row, variable=var, bg=bg,
                                activebackground=bg, selectcolor=BG_PANEL,
                                fg=TEXT, cursor="hand2", relief="flat")
            cb.pack(side="left", padx=4)

            # Columns
            def lbl(text, w, fg_color=TEXT):
                return tk.Label(row, text=text, bg=bg, fg=fg_color,
                                font=FONT_MAIN, width=w, anchor="w",
                                wraplength=0)

            lbl(orphan.dir_name[:30], 26, fg_color=RED).pack(side="left", padx=2)
            lbl(AppLogger.fmt_size(orphan.size_bytes), 10, fg_color=YELLOW).pack(side="left", padx=2)
            lbl(f"{orphan.match_score:.2f}", 7, fg_color=TEXT_DIM).pack(side="left", padx=2)
            lbl((orphan.best_match or "-")[:28], 24, fg_color=TEXT_DIM).pack(side="left", padx=2)
            lbl(orphan.path[:55], 40, fg_color=TEXT_DIM).pack(side="left", padx=2)

    # ══════════════════════════════════════════════════════════════════════════
    #  Selection helpers
    # ══════════════════════════════════════════════════════════════════════════

    def _select_all(self):
        for v in self.check_vars:
            v.set(True)

    def _deselect_all(self):
        for v in self.check_vars:
            v.set(False)

    # ══════════════════════════════════════════════════════════════════════════
    #  Deletion
    # ══════════════════════════════════════════════════════════════════════════

    def _confirm_delete(self):
        selected = [o for o, v in zip(self.orphans, self.check_vars) if v.get()]
        if not selected:
            messagebox.showinfo("Secim Yok", "Lutfen silinecek dizinleri seciniz.")
            return

        total = sum(o.size_bytes for o in selected)
        msg = (
            f"{len(selected)} dizin silinecek.\n"
            f"Toplam: {AppLogger.fmt_size(total)}\n\n"
            f"Bu islem GERI ALINAMAZ.\n"
            f"Devam etmek istiyor musunuz?"
        )
        if not messagebox.askyesno("Silme Onayi", msg, icon="warning"):
            self._log("Silme islemi iptal edildi.", color=TEXT_DIM)
            return

        self.btn_delete.config(state="disabled")
        self.btn_scan.config(state="disabled")
        self.progress.start(10)
        self._set_status("Siliniyor...")
        self._log("--- Silme islemi baslatildi ---", color=YELLOW)
        threading.Thread(target=self._do_delete, args=(selected,), daemon=True).start()

    def _do_delete(self, selected):
        logger  = AppLogger(log_file=LOG_FILE, verbose=False)
        cleaner = Cleaner(logger)

        deleted = 0
        failed  = 0
        freed   = 0

        for orphan in selected:
            path = orphan.path
            if not os.path.exists(path):
                self.after(0, lambda p=path: self._log(f"  [SKIP] Yok: {p}", color=TEXT_DIM))
                continue
            if os.path.islink(path):
                self.after(0, lambda p=path: self._log(f"  [SKIP] Sembolik link: {p}", color=TEXT_DIM))
                continue
            size = orphan.size_bytes or cleaner.get_dir_size(path)
            try:
                import shutil, stat
                shutil.rmtree(path, onerror=Cleaner._handle_readonly)
                freed   += size
                deleted += 1
                logger.log_deletion(path, size, success=True)
                self.after(0, lambda p=path, s=size: self._log(
                    f"  [SILINDI] {p}  ({AppLogger.fmt_size(s)})", color=GREEN))
            except Exception as exc:
                failed += 1
                logger.log_deletion(path, size, success=False)
                self.after(0, lambda p=path, e=str(exc): self._log(
                    f"  [HATA] {p}: {e}", color=RED))

        self.after(0, lambda: self._delete_done(deleted, freed, failed))

    def _delete_done(self, deleted, freed, failed):
        self.progress.stop()
        self.btn_scan.config(state="normal")
        msg = f"{deleted} dizin silindi ({AppLogger.fmt_size(freed)} kurtarildi)"
        if failed:
            msg += f", {failed} basarisiz"
        self._log(f"--- Tamamlandi: {msg} ---", color=GREEN)
        self._set_status(msg)
        self.summary_lbl.config(text=msg, fg=GREEN)
        # Re-scan to refresh list
        self.after(800, self._start_scan)

    # ══════════════════════════════════════════════════════════════════════════
    #  Status bar
    # ══════════════════════════════════════════════════════════════════════════

    def _set_status(self, text: str):
        self.status_lbl.config(text=text)


# ─── Entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = CleanerApp()
    app.mainloop()
