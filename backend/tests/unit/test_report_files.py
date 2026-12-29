"""Names of the report files (spec §4.7): full name first, plain ASCII, no two alike."""

import pytest

from trace_app.domain.report_files import ascii_name, report_file_name


@pytest.mark.parametrize(
    argnames=("name", "written"),
    argvalues=[
        ("Müller", "Mueller"),
        ("Ärni", "Aerni"),
        ("Zoë", "Zoe"),
        ("da Silva", "da-Silva"),
        ("Meier-Huber", "Meier-Huber"),
        ("O'Neil", "ONeil"),
        ("Groß", "Gross"),
        ("Đoković", "Dokovic"),
        ("Mu\u0308ller", "Mueller"),  # ü as u and two dots, as some Macs store it
        ("../../etc", "etc"),
        ("王", ""),
    ],
)
def test_names_in_ascii(name: str, written: str) -> None:
    assert ascii_name(name) == written


def test_the_full_name_comes_first_and_no_two_files_are_alike() -> None:
    names: list[str] = []
    for last, first in [("Müller", "Anna"), ("Mueller", "anna"), ("王", "芳"), ("李", "娜")]:
        names.append(report_file_name(last, first, "M319-INF23A-01", "de", taken=names))
    assert names == [
        "Mueller_Anna_M319-INF23A-01_provisorisch.html",
        "Mueller_anna_2_M319-INF23A-01_provisorisch.html",
        "1_M319-INF23A-01_provisorisch.html",
        "2_M319-INF23A-01_provisorisch.html",
    ]
    english: str = report_file_name("Weber", "Luca", "M1", "en", taken=[])
    assert english == "Weber_Luca_M1_provisional.html"
