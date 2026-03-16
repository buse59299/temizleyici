"""
matcher.py — Software Leftover Cleaner

OrphanMatcher  — compares leftover-candidate directory names against the list
                 of installed applications using difflib fuzzy matching.

Normalisation pipeline (applied to both sides before comparison):
  1. Lowercase
  2. Remove parenthetical content   e.g.  "(64-bit)"  → ""
  3. Remove version numbers          e.g.  "3.11.0"   → ""
  4. Replace non-word characters with spaces
  5. Collapse whitespace
  6. Remove noise words              e.g.  "inc", "corp"

Matching is bidirectional: the directory name token set is compared to every
installed-app normalised name; the maximum ratio wins.
"""

import difflib
import os
import re
from dataclasses import dataclass, field

from app_logger import AppLogger
from config import NOISE_WORDS, FUZZY_THRESHOLD

# Pre-compiled regex patterns (compiled once at import time)
_RE_PARENS   = re.compile(r"\([^)]*\)")          # remove (...)
_RE_VERSION  = re.compile(r"\bv?\d[\d.]*\b")     # remove version numbers
_RE_NON_WORD = re.compile(r"[^\w\s]")            # non-word chars → spaces
_RE_SPACES   = re.compile(r"\s+")                # collapse whitespace


# ─── Result dataclass ─────────────────────────────────────────────────────────

@dataclass
class OrphanResult:
    """Represents one orphaned directory discovered by the matcher."""
    path:         str
    dir_name:     str
    best_match:   str   = ""     # Name of the closest installed app (may be empty)
    match_score:  float = 0.0   # Similarity score 0.0–1.0
    size_bytes:   int   = 0     # Populated later by Cleaner


# ─── Normalisation ────────────────────────────────────────────────────────────

def normalize(name: str) -> str:
    """
    Normalise an application or directory name for fuzzy comparison.
    Returns a clean, lowercase string with version numbers and noise stripped.
    """
    s = name.lower()
    s = _RE_PARENS.sub(" ", s)      # remove (...)
    s = _RE_VERSION.sub(" ", s)     # remove version tokens
    s = _RE_NON_WORD.sub(" ", s)    # punctuation → spaces
    s = _RE_SPACES.sub(" ", s).strip()

    tokens = [t for t in s.split() if t not in NOISE_WORDS and len(t) > 1]
    return " ".join(tokens)


# ─── Matcher ──────────────────────────────────────────────────────────────────

class OrphanMatcher:
    """
    Identify which leftover-candidate directories have no matching installed app.

    Parameters
    ----------
    installed_apps : list[str]
        Raw display names of all installed applications.
    threshold : float
        Similarity cutoff.  Directories with a best score below this value
        are reported as orphans.  Default: FUZZY_THRESHOLD from config.
    logger : AppLogger
    """

    def __init__(
        self,
        installed_apps: list[str],
        logger: AppLogger,
        threshold: float = FUZZY_THRESHOLD,
    ) -> None:
        self.threshold  = threshold
        self.logger     = logger

        # Normalise every installed-app name once and store alongside original
        self._norm_apps: list[tuple[str, str]] = [
            (normalize(app), app)
            for app in installed_apps
            if app and app.strip()
        ]
        self.logger.debug(
            f"OrphanMatcher ready: {len(self._norm_apps)} apps, "
            f"threshold={threshold:.2f}"
        )

    # ── Public API ────────────────────────────────────────────────────────────

    def find_orphans(self, candidate_paths: list[str]) -> list[OrphanResult]:
        """
        Compare each candidate path against the installed-app list.

        Returns a list of OrphanResult objects for every directory whose
        best similarity score is below self.threshold.
        """
        orphans: list[OrphanResult] = []

        for path in candidate_paths:
            dir_name = os.path.basename(path)
            norm_dir = normalize(dir_name)

            if not norm_dir:
                # After normalisation there's nothing to compare → skip
                self.logger.debug(f"Empty normalised name, skipping: {path}")
                continue

            best_score, best_name = self._best_match(norm_dir)

            if best_score >= self.threshold:
                self.logger.log_matched(path, best_name, best_score)
            else:
                self.logger.log_orphan_found(path, best_score, best_name)
                orphans.append(
                    OrphanResult(
                        path=path,
                        dir_name=dir_name,
                        best_match=best_name,
                        match_score=best_score,
                    )
                )

        self.logger.info(
            f"Orphan detection complete: {len(orphans)} orphan(s) found "
            f"out of {len(candidate_paths)} candidates."
        )
        return orphans

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _best_match(self, norm_dir: str) -> tuple[float, str]:
        """
        Return (best_score, raw_app_name) for the installed app most similar
        to the normalised directory name.

        Three scoring passes are combined (take the max):
          1. difflib.SequenceMatcher character-level ratio.
          2. Substring character boost (proportional length ratio).
          3. Token overlap boost: if ALL tokens of the shorter name appear
             in the token set of the longer name the score is set to at least
             0.80.  This handles cases such as dir="nvidia" matching
             app="nvidia usbc driver" or dir="docker" matching "docker desktop".
        """
        best_score = 0.0
        best_name  = ""

        dir_tokens = set(norm_dir.split())

        for norm_app, raw_app in self._norm_apps:
            if not norm_app:
                continue

            # Pass 1: character-level similarity
            ratio = difflib.SequenceMatcher(
                None, norm_dir, norm_app, autojunk=False
            ).ratio()

            # Pass 2: substring character boost
            if norm_dir in norm_app or norm_app in norm_dir:
                shorter = min(len(norm_dir), len(norm_app))
                longer  = max(len(norm_dir), len(norm_app))
                if longer > 0:
                    ratio = max(ratio, shorter / longer)

            # Pass 3: token overlap boost
            app_tokens = set(norm_app.split())
            if dir_tokens and app_tokens:
                shorter_set = dir_tokens if len(dir_tokens) <= len(app_tokens) else app_tokens
                longer_set  = app_tokens if len(dir_tokens) <= len(app_tokens) else dir_tokens
                overlap_count = len(shorter_set & longer_set)
                # All tokens of the smaller name are present in the larger → strong match
                if overlap_count == len(shorter_set) and overlap_count > 0:
                    # Scale: exact single-token match ("git"/"git") → 1.0;
                    # "nvidia" inside 5-word app name → lower but still >= 0.80
                    token_score = 0.80 + 0.20 * (len(shorter_set) / len(longer_set))
                    ratio = max(ratio, token_score)
                elif overlap_count > 0:
                    # Partial overlap — gentle boost
                    partial = overlap_count / max(len(dir_tokens), len(app_tokens))
                    ratio = max(ratio, partial * 0.75)

            if ratio > best_score:
                best_score = ratio
                best_name  = raw_app

        return best_score, best_name
