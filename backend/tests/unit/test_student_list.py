from trace_app.domain.student_list import (
    ListedStudent,
    ListProblem,
    StudentList,
    parse_student_list,
)


def test_comma_list() -> None:
    result: StudentList = parse_student_list("Müller, Anna\nKeller,Ben\n")

    assert result.students == [
        ListedStudent(line=1, last_name="Müller", first_name="Anna", student_number=None),
        ListedStudent(line=2, last_name="Keller", first_name="Ben", student_number=None),
    ]
    assert result.problems == []


def test_columns_copied_from_excel_with_student_number() -> None:
    result: StudentList = parse_student_list("Müller\tAnna\t1042\t\t\nKeller\tBen\n")

    assert result.students[0].student_number == "1042"
    assert result.students[1].student_number is None


def test_empty_lines_are_ignored_and_line_numbers_kept() -> None:
    result: StudentList = parse_student_list(text="\nMüller, Anna\n   \nKeller, Ben")

    assert [s.line for s in result.students] == [2, 4]


def test_lines_without_two_names_are_problems() -> None:
    result: StudentList = parse_student_list(text="Anna Müller\nMüller, Anna, 1042, extra\n, Ben")

    assert result.students == []
    assert [p.reason for p in result.problems] == ["format", "format", "format"]


def test_duplicates_in_the_list_and_in_the_class_are_skipped() -> None:
    result: StudentList = parse_student_list(
        text="Müller, Anna\nMULLER, anna\nKeller, Ben", existing=[("Keller", "Ben")]
    )

    assert [s.last_name for s in result.students] == ["Müller"]
    assert result.problems == [
        ListProblem(line=2, text="MULLER, anna", reason="duplicate_in_list"),
        ListProblem(line=3, text="Keller, Ben", reason="already_in_class"),
    ]
