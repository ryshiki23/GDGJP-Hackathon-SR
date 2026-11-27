import pytest
from fastapi.testclient import TestClient

from backend import api
from backend.form_engine import FormEngine

from .conftest import DEMO_ANSWERS, TODAY, run_through


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("INTERNAL_API_SECRET", "internal-test")
    monkeypatch.setenv("DEMO_ADMIN_TOKEN", "admin-test")
    api.store = api.SubmissionStore()
    return TestClient(api.app)


def _answers():
    e = FormEngine.load(today=TODAY)
    run_through(e, DEMO_ANSWERS)
    return e.to_answers()


def test_submission_flow(client):
    body = {"form_id": "nerima_welfare_allowance", "answers": _answers()}
    assert client.post("/submissions", json=body).status_code == 401
    r = client.post("/submissions", json=body, headers={"X-Internal-Secret": "internal-test"})
    assert r.status_code == 200
    assert r.json()["receipt_no"] == "NRM-0001"
    sub_id = r.json()["id"]

    admin = {"Authorization": "Bearer admin-test"}
    assert client.get("/municipality/submissions").status_code == 401
    items = client.get("/municipality/submissions", headers=admin).json()["items"]
    assert items[0]["receipt_no"] == "NRM-0001"
    detail = client.get(f"/municipality/submissions/{sub_id}", headers=admin).json()
    assert detail["answers"]["recipient"]["dob"] == "1985-04-12"
    rows = {r["label"]: r["value"] for r in detail["rows"]}
    assert rows["生年月日"] == "昭和60年、1985年4月12日"
    assert rows["電話番号"] == "080-1234-5678"
    assert rows["お名前"] == "渡辺\u3000花子（わたなべ\u3000はなこ）"
    assert rows["公金受取口座の利用"] == "公金受取口座を利用しない"
    pdf = client.get(f"/municipality/submissions/{sub_id}/pdf", headers=admin)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    r2 = client.post("/submissions", json=body, headers={"X-Internal-Secret": "internal-test"})
    assert r2.json()["receipt_no"] == "NRM-0002"
