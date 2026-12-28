"""Reading the teacher's points of an evaluation exam from a CSV file."""

from decimal import Decimal

from trace_app.domain.reference_points import (
    PointsColumn,
    PointsFile,
    decode,
    parse_points_file,
    template,
)

COLUMNS: list[PointsColumn] = [
    PointsColumn(exercise_id=11, heading="1", form_id=1, max_points=Decimal(4)),
    PointsColumn(exercise_id=12, heading="2a", form_id=1, max_points=Decimal("2.5")),
]
VARIANTS: list[PointsColumn] = [
    PointsColumn(exercise_id=21, heading="A 1", form_id=1, max_points=Decimal(4)),
    PointsColumn(exercise_id=31, heading="B 1", form_id=2, max_points=Decimal(4)),
]


def test_reads_excel_semicolons_and_decimal_commas() -> None:
    found: PointsFile = parse_points_file(
        "Nachname;Vorname;1;2a;Total\nMüller;Anna;3,5;2;5.5\nKeller;Ben;4;;4\n", COLUMNS
    )
    assert found.problems == []
    assert [(r.line, r.name, r.points) for r in found.rows] == [
        (2, "Müller Anna", {11: Decimal("3.5"), 12: Decimal(2)}),
        (3, "Keller Ben", {11: Decimal(4)}),  # empty cell: not graded
    ]
    assert found.ignored == ["Total"]
    assert found.missing == []


def test_reads_commas_one_name_column_and_says_which_exercises_have_no_column() -> None:
    found: PointsFile = parse_points_file("Name,1\nAnna Müller,2.5\n\n", COLUMNS)
    assert [(r.name, r.points) for r in found.rows] == [("Anna Müller", {11: Decimal("2.5")})]
    assert found.missing == ["2a"]


def test_reads_excels_own_encoding_and_utf8_with_bom() -> None:
    assert decode("Müller".encode("cp1252")) == "Müller"
    assert decode("﻿Müller".encode()) == "Müller"


def test_bad_cells_are_problems_and_nothing_of_their_row_is_kept() -> None:
    found: PointsFile = parse_points_file(
        "Nachname;Vorname;1;2a\nA;B;5;1\nC;D;x;1\nE;F;1.255;\nG;H;-1;\n;;2;\nI;J;1e30;\n",
        COLUMNS,
    )
    assert [(p.line, p.reason, p.column, p.text) for p in found.problems] == [
        (2, "too_many_points", "1", "5"),
        (3, "not_a_number", "1", "x"),
        (4, "too_many_decimals", "1", "1.255"),
        (5, "not_a_number", "1", "-1"),
        (6, "no_name", None, ";;2;"),
        (7, "too_many_points", "1", "1e30"),  # not a crash when rounding it
    ]
    assert found.rows == []


def test_a_file_without_names_or_exercises_says_so() -> None:
    assert [p.reason for p in parse_points_file("", COLUMNS).problems] == ["no_header"]
    assert [p.reason for p in parse_points_file("x;y\n1;2\n", COLUMNS).problems] == [
        "no_name_column",
        "no_exercise_column",
    ]


def test_with_variants_a_student_has_points_in_one_variant_only() -> None:
    found: PointsFile = parse_points_file("Name;A 1;B 1\nAnna;3;\nBen;2;1\n", VARIANTS)
    assert [(r.name, r.points) for r in found.rows] == [("Anna", {21: Decimal(3)})]
    assert [(p.line, p.reason) for p in found.problems] == [(3, "two_variants")]


def test_the_template_has_the_students_and_their_points_and_reads_back() -> None:
    text: str = template(
        columns=COLUMNS,
        students=[("Müller", "Anna"), ("Keller", "Ben")],
        points={(7, 11): Decimal("3.5")},
        student_ids=[7, 8],
        german=True,
    )
    assert text == "﻿Nachname;Vorname;1;2a\r\nMüller;Anna;3.5;\r\nKeller;Ben;;\r\n"
    found: PointsFile = parse_points_file(decode(text.encode()), COLUMNS)
    assert [(r.name, r.points) for r in found.rows] == [
        ("Müller Anna", {11: Decimal("3.5")}),
    ]  # Ben has no points yet: his row is skipped, not a problem
    assert found.problems == []


def test_the_template_quotes_names_with_separators_or_quotes() -> None:
    text: str = template(
        columns=COLUMNS[:1],
        students=[('Ochsner "Ochsi"', "Lea; Marie")],
        points={},
        student_ids=[7],
        german=False,
    )
    assert text == '\ufeffLast name;First name;1\r\n"Ochsner ""Ochsi""";"Lea; Marie";\r\n'
