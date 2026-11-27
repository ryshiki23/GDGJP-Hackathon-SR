"""Kanji explanation lookup: 「辺」 → 「周辺の辺」."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "kanji_explanations.json"


@lru_cache(maxsize=1)
def _table() -> dict[str, str]:
    with open(DATA_PATH, encoding="utf-8") as f:
        return json.load(f)


def is_kanji(ch: str) -> bool:
    return "一" <= ch <= "鿿" or ch == "々"


def explain_char(ch: str) -> str | None:
    """Return a familiar-word explanation, or None if the kanji is not in the table.

    Kana are explained by script (「ひらがなの、は」) so they never count as unknown.
    """
    if "ぁ" <= ch <= "ゖ":
        return f"ひらがなの「{ch}」"
    if "ァ" <= ch <= "ヺ" or ch == "ー":
        return f"カタカナの「{ch}」"
    if ch == "々":
        return "同じ字をくり返す「々」"
    return _table().get(ch)


def explain_name(name: str) -> list[tuple[str, str | None]]:
    """Per-character explanations for a name, skipping spaces."""
    return [(ch, explain_char(ch)) for ch in name if not ch.isspace()]
