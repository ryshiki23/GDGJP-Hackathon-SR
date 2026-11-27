"""PDF rendering: draw answers onto the blank municipal form, fully in memory."""

from __future__ import annotations

import io
import json
import logging
from datetime import date
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from .parsers import era_of, hiragana_to_katakana
from .readback import format_phone

logger = logging.getLogger("amanai.pdf")

ROOT = Path(__file__).resolve().parent.parent
FONT_PATH = ROOT / "fonts" / "NotoSansJP-Medium.ttf"
FONT = "NotoSansJP"
FONT_SIZE = 10

_font_registered = False


def _register_font() -> None:
    global _font_registered
    if not _font_registered:
        pdfmetrics.registerFont(TTFont(FONT, str(FONT_PATH)))
        _font_registered = True


def load_mapping(form_id: str) -> dict:
    with open(ROOT / "forms" / form_id / "mapping.json", encoding="utf-8") as f:
        return json.load(f)["mapping"]


def _placed(rule: dict) -> bool:
    """Mapping entries at (0, 0) are placeholders that were never calibrated."""
    return not (rule.get("x", 0) == 0 and rule.get("y", 0) == 0)


class _Drawer:
    def __init__(self, c: canvas.Canvas):
        self.c = c
        self.placed: list[str] = []

    def text(self, key: str, rule: dict, value: str) -> None:
        if not _placed(rule):
            logger.info("pdf skip uncalibrated key=%s", key)
            return
        size = rule.get("font_size", FONT_SIZE)
        self.c.setFont(FONT, size)
        max_width = rule.get("max_width")
        if max_width:
            while size > 6 and pdfmetrics.stringWidth(value, FONT, size) > max_width:
                size -= 0.5
            self.c.setFont(FONT, size)
        self.c.drawString(rule["x"], rule["y"], value)
        self.placed.append(key)

    def circle(self, key: str, opt: dict, radius: float = 7) -> None:
        x, y = opt["x"], opt["y"]
        rx, ry = opt.get("rx", opt.get("r", radius)), opt.get("ry", opt.get("r", radius))
        self.c.setLineWidth(0.9)
        self.c.ellipse(x - rx, y - ry, x + rx, y + ry, stroke=1, fill=0)
        self.placed.append(key)

    def check(self, key: str, rule: dict) -> None:
        # A hand-drawn style check mark inside the box.
        x, y = rule["x"], rule["y"]
        self.c.setLineWidth(1.2)
        p = self.c.beginPath()
        p.moveTo(x - 3, y + 1)
        p.lineTo(x, y - 3)
        p.lineTo(x + 5, y + 5)
        self.c.drawPath(p, stroke=1, fill=0)
        self.c.setLineWidth(1)
        self.placed.append(key)


def _draw(drawer: _Drawer, key: str, rule: dict, value) -> None:
    t = rule.get("type")
    if value is None or value == "":
        return

    if t == "text":
        text = str(value)
        if rule.get("format") == "phone":
            text = format_phone(text)
        if rule.get("katakana"):
            text = hiragana_to_katakana(text)
        for suffix in rule.get("strip_suffixes", []):
            text = text.removesuffix(suffix)
        drawer.text(key, rule, text)

    elif t in ("date_split", "date_split_era"):
        d = date.fromisoformat(str(value))
        if t == "date_split_era" or rule.get("era_year"):
            era, y = era_of(d)
            year = str(y)
            if rule.get("era_year") == "prefix":
                year = f"{era.name}{'元' if y == 1 else y}"
            era_rule = rule.get("era")
            if era_rule and era.code in era_rule.get("options", {}):
                drawer.circle(key + ".era", era_rule["options"][era.code], era_rule.get("r", 6))
        else:
            year = str(d.year)
        for part, v in (("year", year), ("month", str(d.month)), ("day", str(d.day))):
            if part in rule:
                drawer.text(f"{key}.{part}", rule[part], v)

    elif t in ("char_split", "char_split_irregular"):
        # One character per box; x values are box centers.
        if t == "char_split":
            xs = [rule["start_x"] + i * rule["spacing_x"] for i in range(len(str(value)))]
        else:
            xs = rule["x_coords"]
        drawer.c.setFont(FONT, rule.get("font_size", FONT_SIZE))
        chars = str(value)
        if len(chars) > len(xs):
            logger.warning("pdf value longer than boxes key=%s", key)
        for ch, x in zip(chars, xs):
            if not ch.isspace():
                drawer.c.drawCentredString(x, rule["y"], ch)
        drawer.placed.append(key)

    elif t == "boolean_circle":
        opt = rule.get("options", {}).get(str(value))
        if opt:
            drawer.circle(key, opt, rule.get("r", 7))
        else:
            logger.warning("pdf no option for key=%s", key)

    elif t == "boolean_check":
        if value is True:
            drawer.check(key, rule)

    else:
        logger.warning("pdf unknown rule type=%s key=%s", t, key)


def _walk(drawer: _Drawer, answers: dict, mapping: dict, prefix: str = "") -> None:
    for key, rule in mapping.items():
        if not isinstance(rule, dict):
            continue
        full = f"{prefix}{key}"
        if "type" in rule:
            src = rule.get("source", key)
            _draw(drawer, full, rule, answers.get(src))
        else:
            sub = answers.get(key)
            if isinstance(sub, dict):
                _walk(drawer, sub, rule, full + ".")


def render_pdf(answers: dict, form_id: str = "nerima_welfare_allowance") -> tuple[bytes, list[str]]:
    """Return (pdf bytes, list of mapping keys that were drawn)."""
    _register_font()
    mapping = load_mapping(form_id)
    blank = ROOT / "forms" / form_id / "blank_form.pdf"

    writer = PdfWriter(clone_from=str(blank))
    page = writer.pages[0]
    w, h = float(page.mediabox.width), float(page.mediabox.height)

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(w, h))
    drawer = _Drawer(c)
    _walk(drawer, answers, mapping)
    c.save()
    buf.seek(0)

    page.merge_page(PdfReader(buf).pages[0])
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue(), drawer.placed
