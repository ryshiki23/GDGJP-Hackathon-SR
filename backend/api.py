"""FastAPI service: receives submissions from the agent and serves the demo
municipality reception screen.

Run: uv run uvicorn backend.api:app --port 8000
"""

from __future__ import annotations

import json
import logging
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Response
from pydantic import BaseModel

from .form_engine import FORMS_DIR
from .pdf import render_pdf
from .readback import format_phone, say_date
from .store import SubmissionStore

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env.local")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("amanai.api")

app = FastAPI(title="AmanAI demo API")
store = SubmissionStore()


def _require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise HTTPException(status_code=500, detail=f"{name} is not configured")
    return value


def require_internal(x_internal_secret: str | None = Header(default=None)) -> None:
    expected = _require_env("INTERNAL_API_SECRET")
    if not x_internal_secret or not secrets.compare_digest(x_internal_secret, expected):
        raise HTTPException(status_code=401, detail="unauthorized")


def require_admin(authorization: str | None = Header(default=None)) -> None:
    expected = _require_env("DEMO_ADMIN_TOKEN")
    token = (authorization or "").removeprefix("Bearer ").strip()
    if not token or not secrets.compare_digest(token, expected):
        raise HTTPException(status_code=401, detail="unauthorized")


_INSTITUTION_SUFFIX = {"銀行": "銀行", "信金": "信用金庫", "信組": "信用組合", "農協": "農業協同組合"}


def _display_rows(form_id: str, answers: dict) -> list[dict]:
    """Labelled, human-readable rows for the reception screen."""
    with open(FORMS_DIR / form_id / "form.json", encoding="utf-8") as f:
        fields = json.load(f)["fields"]
    rows = []
    for fdef in fields:
        key = fdef.get("pdf_key")
        if not key:
            continue
        node = answers
        for part in key.split("."):
            node = node.get(part) if isinstance(node, dict) else None
        if node is None:
            continue
        t = fdef["type"]
        if t == "date" or key == "submission_date":
            value = say_date(node)
        elif t == "phone":
            value = format_phone(node)
        elif t == "bool":
            value = fdef.get("true_label", "はい") if node else fdef.get("false_label", "いいえ")
        elif key == "recipient.name":
            reading = answers.get("recipient", {}).get("name_reading")
            value = f"{node}（{reading}）" if reading else str(node)
        elif key == "recipient.address_detail":
            value = f"練馬区{node}"
        elif key == "bank_transfer.financial_institution_":
            kind = answers.get("bank_transfer", {}).get("financial_institution_type", "")
            value = f"{node}{_INSTITUTION_SUFFIX.get(kind, '')}"
        elif key == "bank_transfer.branch_name":
            value = f"{node}支店"
        elif key == "recipient.age":
            value = f"{node}歳"
        else:
            value = str(node)
        rows.append({"label": fdef["label"], "value": value})
    return rows


class SubmissionIn(BaseModel):
    form_id: str
    answers: dict


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/submissions", dependencies=[Depends(require_internal)])
def create_submission(body: SubmissionIn) -> dict:
    sub = store.add(body.form_id, body.answers)
    logger.info("submission received id=%s receipt=%s form=%s", sub.id, sub.receipt_no, sub.form_id)
    return {"id": sub.id, "receipt_no": sub.receipt_no}


@app.get("/municipality/submissions", dependencies=[Depends(require_admin)])
def list_submissions() -> dict:
    return {"items": [s.summary() for s in store.list()]}


@app.get("/municipality/submissions/{submission_id}", dependencies=[Depends(require_admin)])
def get_submission(submission_id: str) -> dict:
    sub = store.get(submission_id)
    if sub is None:
        raise HTTPException(status_code=404, detail="not found")
    return {**sub.detail(), "rows": _display_rows(sub.form_id, sub.answers)}


@app.get("/municipality/submissions/{submission_id}/pdf", dependencies=[Depends(require_admin)])
def get_submission_pdf(submission_id: str) -> Response:
    sub = store.get(submission_id)
    if sub is None:
        raise HTTPException(status_code=404, detail="not found")
    pdf, _ = render_pdf(sub.answers, form_id=sub.form_id)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{sub.receipt_no}.pdf"'},
    )
