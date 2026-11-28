from datetime import date

import pytest

from backend import parsers
from backend.parsers import ParseError

TODAY = date(2026, 11, 27)


@pytest.mark.parametrize("text", [
    "1985-04-12", "1985/4/12", "1985年4月12日", "１９８５年４月１２日",
    "昭和60年4月12日", "昭和六十年四月十二日", "S60.4.12", "昭和 60年 4月 12日",
])
def test_parse_date_variants(text):
    assert parsers.parse_date(text, today=TODAY) == date(1985, 4, 12)


def test_parse_date_era_boundaries():
    assert parsers.parse_date("平成元年1月8日", today=TODAY) == date(1989, 1, 8)
    assert parsers.parse_date("昭和64年1月7日", today=TODAY) == date(1989, 1, 7)
    assert parsers.parse_date("令和元年5月1日", today=TODAY) == date(2019, 5, 1)
    with pytest.raises(ParseError):
        parsers.parse_date("昭和64年1月8日", today=TODAY)  # already 平成
    with pytest.raises(ParseError):
        parsers.parse_date("令和元年4月30日", today=TODAY)  # still 平成


@pytest.mark.parametrize("text", ["2027-01-01", "1985-02-30", "昭和60年13月1日", "4月12日", "60年4月12日"])
def test_parse_date_invalid(text):
    with pytest.raises(ParseError):
        parsers.parse_date(text, today=TODAY)


def test_age():
    assert parsers.age_on(date(1985, 4, 12), TODAY) == 41
    assert parsers.age_on(date(2006, 11, 28), TODAY) == 19
    assert parsers.age_on(date(2006, 11, 27), TODAY) == 20


def test_era_of():
    era, year = parsers.era_of(date(1985, 4, 12))
    assert (era.name, era.code, year) == ("昭和", "S", 60)
    assert parsers.era_of(date(2026, 11, 27))[1] == 8


def test_phone():
    assert parsers.parse_phone("080-1234-5678") == "08012345678"
    assert parsers.parse_phone("０３１２３４５６７８") == "0312345678"
    for bad in ["12345", "8012345678", "080123456789"]:
        with pytest.raises(ParseError):
            parsers.parse_phone(bad)


def test_digits_max_length():
    assert parsers.parse_digits("1234567", max_length=7) == "1234567"
    with pytest.raises(ParseError):
        parsers.parse_digits("12345678", max_length=7)


def test_kana():
    assert parsers.parse_kana("ワタナベ ハナコ") == "ワタナベ　ハナコ"
    assert parsers.parse_kana("わたなべ　はなこ") == "ワタナベ　ハナコ"
    assert parsers.parse_kana("ｻﾄｳ ｼﾞﾛｳ") == "サトウ　ジロウ"
    for bad in ["渡辺花子", "WATANABE", ""]:
        with pytest.raises(ParseError):
            parsers.parse_kana(bad)


def test_enum():
    opts = ["有", "無", "申請中", "申請予定"]
    assert parsers.parse_enum("申請中", opts) == "申請中"
    assert parsers.parse_enum(" 無 ", opts) == "無"
    assert parsers.parse_enum("いいえ", opts, {"いいえ": "無"}) == "無"
    with pytest.raises(ParseError):
        parsers.parse_enum("たぶん", opts)
    assert parsers.parse_enum("一級", ["1級", "2級"]) == "1級"


def test_bool():
    assert parsers.parse_bool("利用しない") is False
    assert parsers.parse_bool("はい") is True
    assert parsers.parse_bool(False) is False
    with pytest.raises(ParseError):
        parsers.parse_bool("わからない")


def test_name_and_reading():
    assert parsers.parse_name("渡辺 花子") == "渡辺　花子"
    assert parsers.parse_name("渡辺花子さん") == "渡辺花子"
    assert parsers.parse_reading("ワタナベ ハナコ") == "わたなべ　はなこ"
    with pytest.raises(ParseError):
        parsers.parse_name("Hanako")


def test_spoken_digits():
    assert parsers.parse_phone("ゼロハチゼロ、イチニーサンヨン、ゴーロクナナハチ") == "08012345678"
    assert parsers.parse_phone("〇八〇 一二三四 五六七八") == "08012345678"
    assert parsers.parse_phone("ぜろはちぜろいちにさんよんごろくななはち") == "08012345678"
    assert parsers.parse_digits("いちにさんよんごろく") == "123456"
    assert parsers.parse_digits("123の456") == "123456"
