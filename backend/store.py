"""In-memory submission store. Data disappears on restart (acceptable for the demo)."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class Submission:
    id: str
    receipt_no: str
    form_id: str
    answers: dict
    received_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    status: str = "受付済"

    def summary(self) -> dict:
        recipient = self.answers.get("recipient", {})
        return {
            "id": self.id,
            "receipt_no": self.receipt_no,
            "form_id": self.form_id,
            "received_at": self.received_at,
            "status": self.status,
            "recipient_name": recipient.get("name"),
        }

    def detail(self) -> dict:
        return {**self.summary(), "answers": self.answers}


class SubmissionStore:
    def __init__(self, prefix: str = "NRM") -> None:
        self._prefix = prefix
        self._lock = threading.Lock()
        self._items: dict[str, Submission] = {}
        self._counter = 0

    def add(self, form_id: str, answers: dict) -> Submission:
        with self._lock:
            self._counter += 1
            sub = Submission(
                id=uuid.uuid4().hex[:12],
                receipt_no=f"{self._prefix}-{self._counter:04d}",
                form_id=form_id,
                answers=answers,
            )
            self._items[sub.id] = sub
            return sub

    def list(self) -> list[Submission]:
        with self._lock:
            return sorted(self._items.values(), key=lambda s: s.received_at, reverse=True)

    def get(self, submission_id: str) -> Submission | None:
        with self._lock:
            return self._items.get(submission_id)
