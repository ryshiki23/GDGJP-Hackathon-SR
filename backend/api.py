"""FastAPI service: receives submissions from the agent and serves the demo
municipality reception screen.

Run: uv run uvicorn backend.api:app --port 8000
"""

from __future__ import annotations

import logging
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Response
from pydantic import BaseModel

from .pdf import render_pdf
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
    return sub.detail()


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
