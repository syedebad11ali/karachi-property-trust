"""Server-only ownership lookup used by the verification endpoint.

Owner names live only in ``backend/datasets`` and are read here, never in ``Store`` and
never sent to a client. The only thing this module can say about a name is whether it
matches the registered owner. Previous owners are deliberately not loaded at all.
"""
from __future__ import annotations

import csv
import hmac
import unicodedata
from collections import Counter
from pathlib import Path

# Honorifics that may be dropped, and only from the START of a name. "syed" / "sayyid" are NOT here: they are part of the name, so "Ali Raza" is
# not the same name as "Syed Ali Raza" (G6.2a D6; before, they were stripped anywhere, which made those two compare equal).
_LEADING_HONORIFICS = frozenset({"mr", "mrs", "ms", "miss", "dr"})
# A one-letter difference only counts as a near variant between parts of at least this many letters; for shorter parts it is a different name.
_MIN_LETTERS_FOR_NEAR_VARIANT = 5


def normalise_name(value) -> str:
    """Lower-case, fold accents and full-width forms, turn punctuation into spaces, drop leading honorifics, collapse whitespace.

    Returns "" for anything that is not a usable name: not a string, no letters, or containing a digit (a digit is never harmless formatting, so
    "Ahmed2" must not be read as "Ahmed"). Letters of any script are kept.
    """
    if not isinstance(value, str):
        return ""
    text = "".join(ch for ch in unicodedata.normalize("NFKD", value) if not unicodedata.combining(ch)).casefold()
    if any(ch.isdigit() for ch in text):
        return ""
    tokens = "".join(ch if ch.isalpha() else " " for ch in text).split()
    while len(tokens) > 1 and tokens[0] in _LEADING_HONORIFICS:
        tokens.pop(0)
    return " ".join(tokens)


def _one_edit_apart(x: str, y: str) -> bool:
    """True when x and y differ by exactly one substituted, inserted or deleted letter."""
    if x == y or abs(len(x) - len(y)) > 1:
        return False
    if len(x) == len(y):
        return sum(1 for p, q in zip(x, y) if p != q) == 1
    short, long_ = (x, y) if len(x) < len(y) else (y, x)
    return any(long_[:i] + long_[i + 1:] == short for i in range(len(long_)))


def _near_variant(owner: list[str], claimed: list[str]) -> bool:
    """Two different names that may still be the same person written differently, so that neither a match nor a proven mismatch is justified:
    the same parts in another order; one name containing all the parts of the other (at least two parts, for example a missing "Syed" or
    middle name); or the same parts with one part a single letter off (parts of five or more letters, for example Muhammad/Mohammad)."""
    if sorted(owner) == sorted(claimed):
        return True
    small, big = (owner, claimed) if len(owner) <= len(claimed) else (claimed, owner)
    if len(small) >= 2 and len(small) < len(big) and not (Counter(small) - Counter(big)):
        return True
    if len(owner) == len(claimed):
        differing = [(a, b) for a, b in zip(owner, claimed) if a != b]
        if len(differing) == 1:
            a, b = differing[0]
            return min(len(a), len(b)) >= _MIN_LETTERS_FOR_NEAR_VARIANT and _one_edit_apart(a, b)
    return False


class OwnershipIndex:
    """property id (upper-case) -> normalised registered owner name, or None when the dataset gives that id more than one different owner."""

    def __init__(self, data_dir: Path):
        self._owners: dict[str, str | None] = {}
        for path in sorted(Path(data_dir).glob("*.csv")):
            with open(path, encoding="utf-8-sig", newline="") as fh:
                for row in csv.DictReader(fh):
                    pid = (row.get("Property ID") or "").strip().upper()
                    owner = normalise_name(row.get("Owner Name") or row.get("Property Owner") or "")
                    if not pid or not owner:
                        continue
                    known = self._owners.get(pid, owner)
                    self._owners[pid] = owner if known == owner else None   # conflicting owners for one id: ambiguous, never guessed

    def compare(self, property_id, claimed_name) -> str:
        """Return ``match`` | ``mismatch`` | ``unable_to_verify`` (never a name).

        match            identical after normalisation.
        unable_to_verify not enough evidence: unknown or ambiguous property, an unusable or very short name, or a near variant of the owner's name.
        mismatch         a clearly different name.
        """
        pid = str(property_id or "").strip().upper()
        owner = self._owners.get(pid)
        claimed = normalise_name(claimed_name)
        if not pid or owner is None or len(claimed) < 3:
            return "unable_to_verify"
        if hmac.compare_digest(owner.encode(), claimed.encode()):
            return "match"
        return "unable_to_verify" if _near_variant(owner.split(), claimed.split()) else "mismatch"
