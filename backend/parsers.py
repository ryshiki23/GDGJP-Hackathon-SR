"""Deterministic parsing and validation. No LLM involved.

Every parser takes raw input (from the LLM tool call) and returns the
normalized value, or raises ParseError with a short Japanese message that the agent
can relay to the user.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date


class ParseError(ValueError):
    """Raised when an input value is invalid. The message is user-facing Japanese."""


# ---------------------------------------------------------------------------
# Japanese eras
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Era:
    name: str  # 昭和
    code: str  # S
    start: date  # first day of the era


ERAS: list[Era] = [
    Era("明治", "M", date(1868, 10, 23)),
    Era("大正", "T", date(1912, 7, 30)),
    Era("昭和", "S", date(1926, 12, 25)),
    Era("平成", "H", date(1989, 1, 8)),
    Era("令和", "R", date(2019, 5, 1)),
]
_ERA_BY_NAME = {e.name: e for e in ERAS}
_ERA_BY_CODE = {e.code: e for e in ERAS}


def era_of(d: date) -> tuple[Era, int]:
    """Return (era, year within era) for a Gregorian date."""
    for era in reversed(ERAS):
        if d >= era.start:
            return era, d.year - era.start.year + 1
    raise ParseError("明治より前の日付には対応していません。")


def _era_end(era: Era) -> date | None:
    idx = ERAS.index(era)
    return ERAS[idx + 1].start if idx + 1 < len(ERAS) else None


# ---------------------------------------------------------------------------
# Character normalization
# ---------------------------------------------------------------------------

_KANJI_DIGITS = {"〇": 0, "零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
                 "六": 6, "七": 7, "八": 8, "九": 9}
_KANJI_UNITS = {"十": 10, "百": 100, "千": 1000}


def nfkc(text: str) -> str:
    """Full-width digits/letters → half-width; half-width kana → full-width."""
    return unicodedata.normalize("NFKC", text)


def kanji_number_to_int(text: str) -> int:
    """'六十' → 60, '十二' → 12, '二〇二六' → 2026, '元' → 1."""
    if text == "元":
        return 1
    if text.isdigit():
        return int(text)
    if all(ch in _KANJI_DIGITS for ch in text):
        return int("".join(str(_KANJI_DIGITS[ch]) for ch in text))
    total, current = 0, 0
    for ch in text:
        if ch in _KANJI_DIGITS:
            current = _KANJI_DIGITS[ch]
        elif ch in _KANJI_UNITS:
            total += (current or 1) * _KANJI_UNITS[ch]
            current = 0
        else:
            raise ParseError(f"数字として読めません: {text}")
    return total + current


def _replace_kanji_numbers(text: str) -> str:
    return re.sub(r"[〇零一二三四五六七八九十百千元]+",
                  lambda m: str(kanji_number_to_int(m.group(0))), text)


# Spoken digit words, longest first. Used when a number arrives as words, e.g.
# 「ゼロハチゼロ」 or 「〇八〇」, instead of digits.
_DIGIT_WORDS = sorted({
    "ゼロ": "0", "レイ": "0", "マル": "0", "イチ": "1", "ニー": "2", "ニ": "2", "サン": "3",
    "ヨン": "4", "シ": "4", "ゴー": "5", "ゴ": "5", "ロク": "6", "ナナ": "7", "シチ": "7",
    "ハチ": "8", "キュウ": "9", "キュー": "9", "ク": "9",
}.items(), key=lambda kv: -len(kv[0]))


def digits_only(text: str) -> str:
    """Strip everything except digits (after full-width normalization).

    Kanji digits (〇八〇) and kana digit words (ゼロハチゼロ) are converted one by one.
    """
    s = nfkc(str(text))
    s = "".join(str(_KANJI_DIGITS[c]) if c in _KANJI_DIGITS else c for c in s)
    s = hiragana_to_katakana(s)
    if not re.search(r"\d", s) or re.search(r"[ァ-ヶ]", s):
        for word, digit in _DIGIT_WORDS:
            s = s.replace(word, digit)
    return re.sub(r"\D", "", s)


# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------

_ERA_ALIASES = {"明治": "M", "大正": "T", "昭和": "S", "平成": "H", "令和": "R"}


def parse_date(text: str, today: date | None = None) -> date:
    """Parse 和暦 or 西暦 into a date. Must be a real date and not in the future.

    Accepts e.g. '1985-04-12', '1985/4/12', '1985年4月12日', '昭和60年4月12日',
    '昭和六十年四月十二日', 'S60.4.12', 'H元年1月8日'.
    """
    today = today or date.today()
    raw = nfkc(str(text)).strip().replace(" ", "")
    if not raw:
        raise ParseError("日付が空です。")
    s = _replace_kanji_numbers(raw)

    era: Era | None = None
    for name, code in _ERA_ALIASES.items():
        if s.startswith(name):
            era = _ERA_BY_CODE[code]
            s = s[len(name):]
            break
    else:
        m = re.match(r"^([MTSHRmtshr])\.?(?=\d)", s)
        if m:
            era = _ERA_BY_CODE[m.group(1).upper()]
            s = s[m.end():]

    m = re.match(r"^(\d{1,4})[年\-/\.](\d{1,2})[月\-/\.](\d{1,2})日?$", s)
    if not m:
        raise ParseError("日付を読み取れませんでした。年・月・日を教えてください。")
    y, mo, d = (int(g) for g in m.groups())

    if era is not None:
        if y < 1:
            raise ParseError("和暦の年が正しくありません。")
        y = era.start.year + y - 1
    elif y < 100:
        raise ParseError("年がはっきりしません。昭和や平成、または西暦4桁で教えてください。")

    try:
        result = date(y, mo, d)
    except ValueError:
        raise ParseError("存在しない日付です。もう一度教えてください。") from None

    if era is not None:
        end = _era_end(era)
        if result < era.start or (end is not None and result >= end):
            raise ParseError(f"{era.name}の範囲外の日付です。もう一度教えてください。")
    if result > today:
        raise ParseError("未来の日付は入力できません。")
    return result


def age_on(dob: date, today: date) -> int:
    years = today.year - dob.year
    if (today.month, today.day) < (dob.month, dob.day):
        years -= 1
    return years


# ---------------------------------------------------------------------------
# Numbers
# ---------------------------------------------------------------------------


def parse_phone(text: str) -> str:
    d = digits_only(text)
    if not d.startswith("0"):
        raise ParseError("電話番号はゼロから始まる番号を入力してください。")
    if not 10 <= len(d) <= 11:
        raise ParseError("電話番号は10桁か11桁で入力してください。")
    return d


def parse_digits(text: str, max_length: int | None = None, min_length: int = 1) -> str:
    d = digits_only(text)
    if len(d) < min_length:
        raise ParseError("番号が入力されていません。")
    if max_length is not None and len(d) > max_length:
        raise ParseError(f"番号は{max_length}桁以内で入力してください。")
    return d


# ---------------------------------------------------------------------------
# Kana
# ---------------------------------------------------------------------------

_KATAKANA_RE = re.compile(r"^[ァ-ヺー　]+$")


def hiragana_to_katakana(text: str) -> str:
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in text)


def parse_kana(text: str) -> str:
    """Katakana only (hiragana is converted). Spaces become a single full-width space."""
    s = nfkc(str(text)).strip()
    s = hiragana_to_katakana(s)
    s = re.sub(r"[\s　・]+", "　", s)
    if not s or not _KATAKANA_RE.match(s):
        raise ParseError("カタカナで入力してください。")
    return s


# ---------------------------------------------------------------------------
# Names, text, enums, bools
# ---------------------------------------------------------------------------

_NAME_CHAR_RE = re.compile(r"^[一-鿿々ぁ-ゖァ-ヺー　]+$")


def parse_name(text: str) -> str:
    s = nfkc(str(text)).strip()
    s = re.sub(r"\s+", "　", s)
    s = re.sub(r"(様|さま|さん)$", "", s)
    if not s or not _NAME_CHAR_RE.match(s):
        raise ParseError("お名前を漢字かかなで教えてください。")
    return s


def parse_reading(text: str) -> str:
    """Reading of a name, stored in hiragana with a full-width space separator."""
    s = nfkc(str(text)).strip()
    s = "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)
    s = re.sub(r"[\s　・]+", "　", s)
    if not re.match(r"^[ぁ-ゖー　]+$", s):
        raise ParseError("読み方をひらがなで教えてください。")
    return s


def parse_text(text: str, strip_prefixes: list[str] | None = None) -> str:
    s = nfkc(str(text)).strip()
    for prefix in strip_prefixes or []:
        if s.startswith(prefix):
            s = s[len(prefix):].strip()
    if not s:
        raise ParseError("内容が空です。")
    return s


def _enum_key(text: str) -> str:
    s = nfkc(str(text)).strip()
    s = re.sub(r"\s+", "", s)
    s = _replace_kanji_numbers(s)
    return s


def parse_enum(text: str, options: list[str], aliases: dict[str, str] | None = None) -> str:
    key = _enum_key(text)
    for opt in options:
        if key == _enum_key(opt):
            return opt
    for alias, target in (aliases or {}).items():
        if key == _enum_key(alias):
            return target
    raise ParseError("選択肢から選んでください: " + "、".join(options))


_TRUE = {"true", "はい", "yes", "する", "利用する", "利用します", "使う", "使います", "ある", "有"}
_FALSE = {"false", "いいえ", "no", "しない", "利用しない", "利用しません", "使わない",
          "使いません", "ない", "無"}


def parse_bool(value: object, aliases: dict[str, bool] | None = None) -> bool:
    if isinstance(value, bool):
        return value
    key = _enum_key(str(value)).lower()
    for alias, target in (aliases or {}).items():
        if key == _enum_key(alias).lower():
            return target
    if key in _TRUE:
        return True
    if key in _FALSE:
        return False
    raise ParseError("「はい」か「いいえ」で教えてください。")
