import pytest

from trace_app.domain.exam_codes import (
    ExamCodeError,
    check_code,
    marker_code,
    next_variant,
    suggest_code,
)


def test_codes_are_stored_in_capitals() -> None:
    assert check_code(code=" m319-inf23a-01 ", variants=False) == "M319-INF23A-01"


@pytest.mark.parametrize(
    argnames="code", argvalues=["", "M319 INF23A", "M319--01", "-M319", "M319-", "M319:01", "Ü1"]
)
def test_invalid_codes_are_refused(code: str) -> None:
    with pytest.raises(expected_exception=ExamCodeError):
        check_code(code=code, variants=False)


def test_variants_leave_room_for_their_suffix() -> None:
    twenty: str = "A" * 20
    assert check_code(code=twenty, variants=False) == twenty
    with pytest.raises(expected_exception=ExamCodeError, match="At most 18"):
        check_code(code=twenty, variants=True)
    assert check_code(code="A" * 18, variants=True) == "A" * 18


def test_marker_codes() -> None:
    assert marker_code(exam_code="M319-INF23A-01", variant=None) == "M319-INF23A-01"
    assert marker_code(exam_code="M319-INF23A-01", variant="B") == "M319-INF23A-01-B"


def test_next_variant_takes_the_first_free_letter() -> None:
    assert next_variant(existing=[]) == "A"
    assert next_variant(existing=["A", "C"]) == "B"
    with pytest.raises(expected_exception=ExamCodeError):
        next_variant(existing=list("ABCDEFGHIJKLMNOPQRSTUVWXYZ"))


def test_suggestion_uses_module_class_and_the_first_free_number() -> None:
    assert suggest_code(module_code="m319", class_name="INF23a", start=1, taken=[]) == (
        "M319-INF23A-01"
    )
    taken: list[str] = ["M319-INF23A-03"]
    assert suggest_code(module_code="m319", class_name="INF23a", start=3, taken=taken) == (
        "M319-INF23A-04"
    )


def test_suggestion_cleans_and_shortens_its_parts() -> None:
    code: str = suggest_code(
        module_code="m.319_x", class_name="Bü Informatik 2023", start=1, taken=[]
    )
    assert code == "M319X-BUINFORM-01"
    assert check_code(code=code, variants=True) == code  # always short enough for variants
