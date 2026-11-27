from datetime import date

import pytest

from backend.form_engine import FormEngine

TODAY = date(2026, 11, 27)

DEMO_ANSWERS = {
    "recipient.name": ("渡辺 花子", "わたなべ はなこ"),
    "recipient.dob": "昭和60年4月12日",
    "recipient.address_detail": "練馬一丁目2番3号 サンプルハイツ101",
    "recipient.phone": "080-1234-5678",
    "certificate_type": "身体障害者手帳",
    "certificates.physical_disability_certificate.notebook_number": "123456",
    "certificates.physical_disability_certificate.level": "1級",
    "child_disability_allowance_receipt": "無",
    "facility_admission.status": "入所していない",
    "public_account_usage": False,
    "bank_transfer.financial_institution_": "サンプル銀行",
    "bank_transfer.financial_institution_type": "銀行",
    "bank_transfer.branch_name": "練馬支店",
    "bank_transfer.account_number": "1234567",
    "bank_transfer.account_kana": "ワタナベ ハナコ",
}


@pytest.fixture
def engine() -> FormEngine:
    return FormEngine.load(today=TODAY)


def run_through(engine: FormEngine, answers: dict) -> list[str]:
    """Answer and confirm every question in order; return the asked field ids."""
    asked = []
    while (f := engine.next_field()) is not None:
        fid = f["id"]
        asked.append(fid)
        value = answers[fid]
        if isinstance(value, tuple):
            result = engine.set_field(fid, value[0], reading=value[1])
        else:
            result = engine.set_field(fid, value)
        assert result.ok, (fid, result.error)
        assert engine.confirm_field(fid).ok
    return asked
