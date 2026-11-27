"""Form engine: the single source of truth for answers.

The LLM can change state only through the agent's tool calls, which call methods here.
Values are never logged; only field ids and statuses are.
"""

from __future__ import annotations

import json
import logging
import operator
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from . import parsers
from .kanji import explain_name
from .parsers import ParseError

logger = logging.getLogger("amanai.engine")

FORMS_DIR = Path(__file__).resolve().parent.parent / "forms"

EMPTY, FILLED, CONFIRMED, SKIPPED = "empty", "filled", "confirmed", "skipped"

_OPS = {
    "<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge,
    "==": operator.eq, "!=": operator.ne,
}


@dataclass
class FieldState:
    value: Any = None
    reading: str | None = None
    kanji_source: str | None = None  # "dictionary" | "unknown" | "user_confirmed"
    kanji_note: str | None = None  # user's description of kanji missing from the table
    status: str = EMPTY


@dataclass
class SetResult:
    ok: bool
    field_id: str
    error: str | None = None


@dataclass
class FormEngine:
    definition: dict
    today: date = field(default_factory=date.today)
    consent: bool = False
    summary_read: bool = False
    submitted: bool = False

    def __post_init__(self) -> None:
        self.fields: dict[str, dict] = {f["id"]: f for f in self.definition["fields"]}
        self.order: list[str] = [f["id"] for f in self.definition["fields"]]
        self.state: dict[str, FieldState] = {fid: FieldState() for fid in self.order}
        self._recompute()

    # ------------------------------------------------------------------ loading

    @classmethod
    def load(cls, form_id: str = "nerima_welfare_allowance", today: date | None = None) -> "FormEngine":
        with open(FORMS_DIR / form_id / "form.json", encoding="utf-8") as f:
            definition = json.load(f)
        return cls(definition=definition, today=today or date.today())

    @property
    def form_id(self) -> str:
        return self.definition["form_id"]

    # ------------------------------------------------------------- conditions

    def field_def(self, field_id: str) -> dict:
        if field_id not in self.fields:
            raise KeyError(field_id)
        return self.fields[field_id]

    def is_active(self, field_id: str) -> bool:
        cond = self.fields[field_id].get("when")
        if not cond:
            return True
        ref = self.state.get(cond["field"])
        if ref is None or ref.value is None or ref.status == SKIPPED:
            return False
        if not self.is_active(cond["field"]):
            return False
        try:
            return bool(_OPS[cond["op"]](ref.value, cond["value"]))
        except TypeError:
            return False

    def _recompute(self) -> None:
        """Update computed fields and skip/unskip conditional fields."""
        for fid in self.order:
            fdef = self.fields[fid]
            st = self.state[fid]
            if fdef["type"] == "computed":
                st.value = self._compute(fdef["computed"])
                st.status = CONFIRMED if st.value is not None else EMPTY
                continue
            if not fdef.get("when"):
                continue
            if self.is_active(fid):
                if st.status == SKIPPED:
                    self.state[fid] = FieldState()
            elif self._condition_decided(fid):
                if st.status != SKIPPED:
                    self.state[fid] = FieldState(status=SKIPPED)
            else:
                # Undecided (referenced field not answered yet): back to empty.
                if st.status == SKIPPED:
                    self.state[fid] = FieldState()

    def _condition_decided(self, field_id: str) -> bool:
        cond = self.fields[field_id]["when"]
        ref = self.state.get(cond["field"])
        return ref is not None and (ref.value is not None or ref.status == SKIPPED)

    def _compute(self, expr: str) -> Any:
        if expr == "today":
            return self.today.isoformat()
        if expr.startswith("age_from:"):
            src = self.state[expr.split(":", 1)[1]]
            if src.value is None:
                return None
            return parsers.age_on(date.fromisoformat(src.value), self.today)
        raise ValueError(f"unknown computed expression: {expr}")

    # ------------------------------------------------------------- navigation

    def asked_fields(self) -> list[str]:
        """Fields the user is asked about, in order (active, non-computed)."""
        return [fid for fid in self.order
                if self.fields[fid]["type"] != "computed" and self.is_active(fid)]

    def next_field(self) -> dict | None:
        """The first active, asked field that is not yet confirmed."""
        for fid in self.asked_fields():
            if self.state[fid].status != CONFIRMED:
                return self.fields[fid]
        return None

    def all_confirmed(self) -> bool:
        for fid in self.asked_fields():
            if self.fields[fid].get("required") and self.state[fid].status != CONFIRMED:
                return False
        return True

    def progress(self) -> tuple[int, int]:
        asked = self.asked_fields()
        done = sum(1 for fid in asked if self.state[fid].status == CONFIRMED)
        return done, len(asked)

    # ------------------------------------------------------------- mutations

    def set_field(self, field_id: str, value: Any, reading: str | None = None,
                  kanji_note: str | None = None) -> SetResult:
        if field_id not in self.fields:
            return SetResult(False, field_id, f"不明な項目です: {field_id}")
        fdef = self.fields[field_id]
        if fdef["type"] == "computed":
            return SetResult(False, field_id, "この項目は自動で計算されます。")
        if not self.is_active(field_id):
            return SetResult(False, field_id, "この項目は今回の申請では不要です。")
        try:
            new_state = self._parse(fdef, value, reading)
        except ParseError as e:
            logger.info("set_field rejected field=%s", field_id)
            return SetResult(False, field_id, str(e))
        if new_state.kanji_source == "unknown" and kanji_note:
            new_state.kanji_note = kanji_note.strip()
        self.state[field_id] = new_state
        self.summary_read = False
        self._recompute()
        logger.info("set_field ok field=%s status=%s", field_id, new_state.status)
        return SetResult(True, field_id)

    def _parse(self, fdef: dict, value: Any, reading: str | None) -> FieldState:
        t = fdef["type"]
        st = FieldState(status=FILLED)
        if value is None or (isinstance(value, str) and not value.strip()):
            raise ParseError("値が空です。")
        if t == "name":
            st.value = parsers.parse_name(value)
            if not reading:
                raise ParseError("お名前の読み方も教えてください。")
            st.reading = parsers.parse_reading(reading)
            unknown = [c for c, expl in explain_name(st.value) if expl is None]
            st.kanji_source = "unknown" if unknown else "dictionary"
        elif t == "date":
            st.value = parsers.parse_date(value, today=self.today).isoformat()
        elif t == "phone":
            st.value = parsers.parse_phone(value)
        elif t == "digits":
            st.value = parsers.parse_digits(value, max_length=fdef.get("max_length"))
        elif t == "kana":
            st.value = parsers.parse_kana(value)
        elif t == "enum":
            st.value = parsers.parse_enum(value, fdef["options"], fdef.get("aliases"))
        elif t == "bool":
            st.value = parsers.parse_bool(value)
        elif t == "text":
            text = parsers.parse_text(value, fdef.get("strip_prefixes"))
            for suffix in fdef.get("strip_suffixes", []):
                if text.endswith(suffix) and len(text) > len(suffix):
                    text = text[: -len(suffix)]
                    break
            st.value = text
        else:
            raise ParseError(f"未対応の型です: {t}")
        return st

    def confirm_field(self, field_id: str) -> SetResult:
        st = self.state.get(field_id)
        if st is None:
            return SetResult(False, field_id, f"不明な項目です: {field_id}")
        if st.status != FILLED:
            return SetResult(False, field_id, "まだ回答が入力されていません。")
        st.status = CONFIRMED
        if st.kanji_source == "unknown":
            st.kanji_source = "user_confirmed"
        logger.info("confirm_field field=%s", field_id)
        return SetResult(True, field_id)

    def reject_field(self, field_id: str) -> SetResult:
        if field_id not in self.state:
            return SetResult(False, field_id, f"不明な項目です: {field_id}")
        self.state[field_id] = FieldState()
        self.summary_read = False
        self._recompute()
        logger.info("reject_field field=%s", field_id)
        return SetResult(True, field_id)

    def go_back(self, field_id: str) -> SetResult:
        if field_id not in self.fields or self.fields[field_id]["type"] == "computed":
            return SetResult(False, field_id, f"不明な項目です: {field_id}")
        if not self.is_active(field_id):
            return SetResult(False, field_id, "この項目は今回の申請では不要です。")
        return self.reject_field(field_id)

    # ---------------------------------------------------------------- export

    def to_answers(self) -> dict:
        """Nested answer dict keyed by pdf_key (shape of schema.json)."""
        out: dict = {}
        for fid in self.order:
            fdef, st = self.fields[fid], self.state[fid]
            key = fdef.get("pdf_key")
            if not key or st.value is None or st.status == SKIPPED:
                continue
            if fdef["type"] != "computed" and st.status != CONFIRMED:
                continue
            node = out
            parts = key.split(".")
            for p in parts[:-1]:
                node = node.setdefault(p, {})
            node[parts[-1]] = st.value
            if st.reading:
                node[parts[-1] + "_reading"] = st.reading
        return out

    def summary_items(self) -> list[tuple[dict, FieldState]]:
        return [(self.fields[fid], self.state[fid]) for fid in self.asked_fields()]
