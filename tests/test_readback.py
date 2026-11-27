from backend import readback
from backend.form_engine import FieldState
from backend.kanji import explain_char, explain_name


def test_digits():
    assert readback.say_digits("123") == "イチ、ニ、サン"


def test_phone_grouping():
    s = readback.say_digits("08012345678", readback.phone_groups("08012345678"))
    assert s.startswith("ゼロ、ハチ、ゼロ、の、イチ、ニ、サン、ヨン、の、ゴ")
    assert readback.format_phone("0312345678") == "03-1234-5678"
    assert readback.format_phone("0451234567") == "045-123-4567"


def test_date():
    assert readback.say_date("1985-04-12") == "昭和60年、1985年4月12日"
    assert readback.say_date("2019-05-01") == "令和元年、2019年5月1日"


def test_kanji_table():
    assert explain_char("辺") == "周辺の辺"
    for ch in "渡辺花子":
        assert explain_char(ch) is not None, ch
    assert explain_char("は") == "ひらがなの「は」"
    assert [c for c, _ in explain_name("渡辺 花子")] == list("渡辺花子")


def test_name_readback():
    s = readback.say_name("渡辺　花子", "わたなべ　はなこ")
    assert s.startswith("わたなべ　はなこ様。")
    assert "2文字目、周辺の辺。" in s


def test_name_readback_unknown_kanji():
    fdef = {"id": "recipient.name", "type": "name", "label": "お名前"}
    st = FieldState(value="渡邉　花子", reading="わたなべ　はなこ")
    s = readback.field_readback(fdef, st)
    assert "2文字目は、私の辞書にない字です" in s
    assert "教えていただけますか" in s


def test_field_readbacks():
    st = FieldState(value="1985-04-12")
    s = readback.field_readback({"id": "x", "type": "date", "label": "生年月日"}, st, age=41)
    assert "昭和60年、1985年4月12日" in s and "41歳" in s
    st = FieldState(value="ワタナベ　ハナコ")
    s = readback.field_readback({"id": "x", "type": "kana", "label": "口座名義"}, st)
    assert "ワタナベ　ハナコ" in s
    fdef = {"id": "p", "type": "bool", "label": "公金", "true_label": "利用する", "false_label": "利用しない"}
    assert readback.field_readback(fdef, FieldState(value=False)).startswith("利用しない")
    s = readback.field_readback({"id": "x", "type": "digits", "label": "口座番号"}, FieldState(value="1234567"))
    assert "イチ、ニ、サン、ヨン、ゴ、ロク、ナナ" in s


def test_receipt():
    assert readback.say_code("NRM-0001") == "エヌ、アール、エム、の、ゼロ、ゼロ、ゼロ、イチ"
    assert "エヌ、アール、エム" in readback.receipt_readback("NRM-0001")


def test_summary_contains_all_fields():
    from backend.form_engine import FormEngine
    from .conftest import DEMO_ANSWERS, TODAY, run_through
    e = FormEngine.load(today=TODAY)
    run_through(e, DEMO_ANSWERS)
    s = readback.summary_readback(e)
    assert "練馬区練馬一丁目" in s and "練馬支店" in s and "この内容で申請します" in s


def test_name_readback_with_user_note():
    fdef = {"id": "recipient.name", "type": "name", "label": "お名前"}
    st = FieldState(value="渡邉　花子", reading="わたなべ　はなこ", kanji_note="渡辺の辺の旧字体")
    s = readback.field_readback(fdef, st)
    assert "渡辺の辺の旧字体" in s and s.endswith("よろしいですか？")
