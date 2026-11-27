from datetime import date

from backend.form_engine import CONFIRMED, FILLED, SKIPPED, FormEngine
from backend.pdf import load_mapping, render_pdf

from .conftest import DEMO_ANSWERS, TODAY, run_through


def test_first_question_is_name(engine):
    assert engine.next_field()["id"] == "recipient.name"


def test_age_is_computed_and_guardian_skipped_for_adult(engine):
    asked = run_through(engine, DEMO_ANSWERS)
    assert engine.state["recipient.age"].value == 41
    assert "recipient.age" not in asked
    assert "guardian.name" not in asked and "guardian.phone" not in asked
    assert engine.state["guardian.name"].status == SKIPPED


def test_guardian_asked_for_minor(engine):
    engine.set_field("recipient.name", "渡辺 太郎", reading="わたなべ たろう")
    engine.confirm_field("recipient.name")
    engine.set_field("recipient.dob", "平成20年1月1日")
    assert engine.state["recipient.age"].value == 18
    assert "guardian.name" in engine.asked_fields()
    # Changing to an adult date skips the guardian again.
    engine.set_field("recipient.dob", "1985-04-12")
    assert "guardian.name" not in engine.asked_fields()


def test_only_matching_certificate_is_asked(engine):
    asked = run_through(engine, DEMO_ANSWERS)
    assert "certificates.physical_disability_certificate.notebook_number" in asked
    assert "certificates.ai_techo.notebook_number" not in asked
    assert "certificates.mental_disability_certificate.grade" not in asked


def test_bank_fields_skipped_with_public_account(engine):
    answers = dict(DEMO_ANSWERS, public_account_usage="利用する")
    asked = run_through(engine, answers)
    assert not any(f.startswith("bank_transfer.") for f in asked)
    assert engine.all_confirmed()


def test_facility_name_only_when_admitted(engine):
    answers = dict(DEMO_ANSWERS, **{"facility_admission.status": "入所中",
                                     "facility_admission.facility_name": "サンプル園"})
    asked = run_through(engine, answers)
    assert "facility_admission.facility_name" in asked


def test_validation_errors_do_not_store(engine):
    r = engine.set_field("recipient.dob", "2030-01-01")
    assert not r.ok and r.error
    assert engine.state["recipient.dob"].value is None
    r = engine.set_field("recipient.name", "渡辺 花子")  # reading missing
    assert not r.ok


def test_enum_rejects_unknown(engine):
    engine.set_field("certificate_type", "なし")
    r = engine.set_field("child_disability_allowance_receipt", "たぶん")
    assert not r.ok


def test_kana_validation(engine):
    run = dict(DEMO_ANSWERS)
    run_through(engine, run)
    r = engine.set_field("bank_transfer.account_kana", "渡辺")
    assert not r.ok


def test_confirm_requires_filled(engine):
    assert not engine.confirm_field("recipient.name").ok
    engine.set_field("recipient.name", "渡辺 花子", reading="わたなべ はなこ")
    assert engine.state["recipient.name"].status == FILLED
    assert engine.confirm_field("recipient.name").ok
    assert engine.state["recipient.name"].status == CONFIRMED
    assert engine.state["recipient.name"].kanji_source == "dictionary"


def test_unknown_kanji_becomes_user_confirmed(engine):
    engine.set_field("recipient.name", "渡邉 花子", reading="わたなべ はなこ")  # 邉 not in table
    assert engine.state["recipient.name"].kanji_source == "unknown"
    engine.confirm_field("recipient.name")
    assert engine.state["recipient.name"].kanji_source == "user_confirmed"


def test_go_back_reopens_field(engine):
    run_through(engine, DEMO_ANSWERS)
    assert engine.next_field() is None
    engine.go_back("recipient.phone")
    assert engine.next_field()["id"] == "recipient.phone"
    assert not engine.all_confirmed()


def test_answers_shape(engine):
    run_through(engine, DEMO_ANSWERS)
    a = engine.to_answers()
    assert a["recipient"]["dob"] == "1985-04-12"
    assert a["recipient"]["phone"] == "08012345678"
    assert a["recipient"]["address_detail"].startswith("練馬一丁目")
    assert a["bank_transfer"]["financial_institution_"] == "サンプル"
    assert a["bank_transfer"]["branch_name"] == "練馬"
    assert a["submission_date"] == TODAY.isoformat()
    assert "personal_number" not in a["recipient"]
    assert "certificate_type" not in a


def _mapping_keys(node, prefix=""):
    for key, rule in node.items():
        if not isinstance(rule, dict):
            continue
        if "type" in rule:
            yield prefix + key
        else:
            yield from _mapping_keys(rule, prefix + key + ".")


def test_every_mvp_field_has_a_mapping():
    engine = FormEngine.load(today=TODAY)
    keys = set(_mapping_keys(load_mapping(engine.form_id)))
    for fdef in engine.definition["fields"]:
        if fdef.get("pdf_key"):
            assert fdef["pdf_key"] in keys, fdef["pdf_key"]


def test_full_synthetic_run_renders_pdf(engine):
    run_through(engine, DEMO_ANSWERS)
    pdf, placed = render_pdf(engine.to_answers())
    assert pdf.startswith(b"%PDF")
    expected = {
        "submission_date.year", "recipient.name", "recipient.name_reading",
        "recipient.address_detail", "recipient.dob.era", "recipient.dob.year",
        "recipient.age", "recipient.phone",
        "certificates.physical_disability_certificate.notebook_number",
        "certificates.physical_disability_certificate.level",
        "child_disability_allowance_receipt", "facility_admission.status",
        "bank_transfer.financial_institution_", "bank_transfer.financial_institution_type",
        "bank_transfer.branch_name", "bank_transfer.account_number", "bank_transfer.account_kana",
    }
    assert expected <= set(placed), expected - set(placed)


def test_pdf_check_mark_for_public_account():
    engine = FormEngine.load(today=date(2026, 11, 27))
    run_through(engine, dict(DEMO_ANSWERS, public_account_usage=True))
    _, placed = render_pdf(engine.to_answers())
    assert "public_account_usage" in placed
    assert not any(k.startswith("bank_transfer") for k in placed)
