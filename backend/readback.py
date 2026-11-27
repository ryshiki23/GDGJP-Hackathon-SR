"""Japanese read-back templates. Read-backs are generated here from stored values,
never paraphrased by the LLM."""

from __future__ import annotations

from datetime import date

from .kanji import explain_name
from .parsers import era_of

DIGIT_WORDS = {
    "0": "ゼロ", "1": "イチ", "2": "ニ", "3": "サン", "4": "ヨン",
    "5": "ゴ", "6": "ロク", "7": "ナナ", "8": "ハチ", "9": "キュウ",
}
LETTER_WORDS = {
    "A": "エー", "B": "ビー", "C": "シー", "D": "ディー", "E": "イー", "F": "エフ",
    "G": "ジー", "H": "エイチ", "I": "アイ", "J": "ジェー", "K": "ケー", "L": "エル",
    "M": "エム", "N": "エヌ", "O": "オー", "P": "ピー", "Q": "キュー", "R": "アール",
    "S": "エス", "T": "ティー", "U": "ユー", "V": "ブイ", "W": "ダブリュー", "X": "エックス",
    "Y": "ワイ", "Z": "ゼット",
}
CONFIRM = "よろしいですか？"


# ------------------------------------------------------------------ digits


def phone_groups(digits: str) -> list[str]:
    """Split a Japanese phone number into groups: 080-1234-5678, 03-1234-5678, 045-123-4567."""
    if len(digits) == 11:
        return [digits[:3], digits[3:7], digits[7:]]
    if len(digits) == 10 and digits[:2] in ("03", "06"):
        return [digits[:2], digits[2:6], digits[6:]]
    if len(digits) == 10:
        return [digits[:3], digits[3:6], digits[6:]]
    return [digits]


def format_phone(digits: str) -> str:
    return "-".join(phone_groups(digits))


def say_digits(digits: str, groups: list[str] | None = None) -> str:
    """'08012345678' → 'ゼロ、ハチ、ゼロ、の、イチ、ニ、サン、ヨン、の、…'."""
    parts = groups if groups is not None else [digits]
    return "、の、".join("、".join(DIGIT_WORDS[c] for c in g) for g in parts)


def say_code(code: str) -> str:
    """Receipt numbers like 'NRM-0001' → 'エヌ、アール、エム、の、ゼロ、ゼロ、ゼロ、イチ'."""
    groups = code.upper().split("-")
    return "、の、".join(
        "、".join(DIGIT_WORDS.get(c) or LETTER_WORDS.get(c, c) for c in g) for g in groups
    )


# ------------------------------------------------------------------- dates


def say_date(iso: str) -> str:
    """'1985-04-12' → '昭和60年、1985年4月12日'."""
    d = date.fromisoformat(iso)
    era, year = era_of(d)
    era_year = "元" if year == 1 else str(year)
    return f"{era.name}{era_year}年、{d.year}年{d.month}月{d.day}日"


# ------------------------------------------------------------------- names


def say_name(name: str, reading: str | None) -> str:
    """Reading first, then each character with an explanation."""
    parts = []
    if reading:
        parts.append(f"{reading}様。")
    parts.append("漢字は、")
    chars = explain_name(name)
    for i, (ch, expl) in enumerate(chars, start=1):
        if expl is None:
            parts.append(f"{i}文字目は、私の辞書にない字です。")
        else:
            parts.append(f"{i}文字目、{expl}。")
    return "".join(parts)


def unknown_kanji_positions(name: str) -> list[int]:
    return [i for i, (_, expl) in enumerate(explain_name(name), start=1) if expl is None]


# ------------------------------------------------------------------ fields


def value_text(fdef: dict, value, reading: str | None = None) -> str:
    """Short spoken form of a stored value (used in summaries)."""
    t = fdef["type"]
    if t == "name":
        return f"{value}、{reading}" if reading else str(value)
    if t == "date":
        return say_date(value)
    if t == "phone":
        return say_digits(value, phone_groups(value))
    if t == "digits":
        return say_digits(value)
    if t == "bool":
        return fdef.get("true_label", "はい") if value else fdef.get("false_label", "いいえ")
    if t == "text" and fdef["id"] == "recipient.address_detail":
        return f"練馬区{value}"
    if t == "text" and fdef["id"] == "bank_transfer.branch_name":
        return f"{value}支店"
    return str(value)


def field_readback(fdef: dict, state, age: int | None = None) -> str:
    """Full read-back sentence for one field, ending with a confirmation question."""
    t, label, v = fdef["type"], fdef["label"], state.value
    if t == "name":
        body = say_name(v, state.reading)
        unknown = unknown_kanji_positions(v)
        if unknown and state.kanji_note:
            return body + f"辞書にない字は、{state.kanji_note}、とうかがいました。{CONFIRM}"
        if unknown:
            pos = "、".join(f"{i}文字目" for i in unknown)
            return (body + f"{pos}の漢字を確認させてください。"
                    "どのような字か、よく使う言葉や、へんとつくりで教えていただけますか？")
        return body + CONFIRM
    if t == "date":
        tail = f"現在{age}歳ですね。" if age is not None else ""
        return f"{label}は、{say_date(v)}。{tail}{CONFIRM}"
    if t in ("phone", "digits"):
        return f"入力された{label}は、{value_text(fdef, v)}、です。{CONFIRM}"
    if t == "kana":
        return f"{label}は、{v}、ですね。{CONFIRM}"
    if t == "bool":
        return f"{value_text(fdef, v)}、ですね。{CONFIRM}"
    return f"{label}は、{value_text(fdef, v)}、ですね。{CONFIRM}"


def summary_readback(engine) -> str:
    lines = ["それでは、申請内容をすべて読み上げます。"]
    for fdef, st in engine.summary_items():
        if st.value is None:
            continue
        lines.append(f"{fdef['label']}、{value_text(fdef, st.value, st.reading)}。")
    lines.append("以上です。修正したい項目があれば、項目の名前をおっしゃってください。"
                 "この内容でよろしければ、「この内容で申請します」とおっしゃってください。")
    return "".join(lines)


def receipt_readback(receipt_no: str) -> str:
    return (f"申請を練馬区に送信しました。受付番号は、{say_code(receipt_no)}、です。"
            f"もう一度申し上げます。{say_code(receipt_no)}、です。"
            "受付番号は画面にも大きく表示しています。お疲れさまでした。")
