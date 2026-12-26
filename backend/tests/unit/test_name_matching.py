"""Matching what the name reader read to the students of the class."""

import itertools
import random

import pytest

from trace_app.domain.name_matching import (
    MARGIN,
    Student,
    assignment,
    fit,
    fold,
    forms,
    suggest,
)

KELLER = Student(id=1, first_name="Ben", last_name="Keller")
MUELLER = Student(id=2, first_name="Anna", last_name="Müller")
AERNI = Student(id=3, first_name="Zoë", last_name="Ärni")
HUBER = Student(id=4, first_name="Noah", last_name="Huber")
CLASS = [KELLER, MUELLER, AERNI, HUBER]


def test_names_are_folded_to_plain_lower_case_letters() -> None:
    assert fold("Zoë  Ärni") == "zoe arni"
    assert fold("MÜLLER, Anna.") == "muller anna"
    assert fold("Weber Luca 1985 ___") == "weber luca"


def test_a_student_may_write_their_name_in_many_ways() -> None:
    written: list[str] = forms("Anna Lena", "Müller")
    assert {"anna lena muller", "muller anna lena", "anna lena", "muller"} <= set(written)
    assert {"anna lena m", "muller a", "anna muller", "anna"} <= set(written)


@pytest.mark.parametrize(
    "written",
    ["Ben Keller", "Keller Ben", "BEN KELLER", "Keller", "Ben K.", "Name: Ben Keller"],
)
def test_every_way_of_writing_the_name_fits_fully(written: str) -> None:
    assert fit([written], KELLER) == pytest.approx(1.0)


def test_a_later_guess_counts_a_little_less_and_a_misreading_less_still() -> None:
    assert fit(["xyz", "Ben Keller"], KELLER) == pytest.approx(0.97)
    assert 0.6 < fit(["Ben Keler"], KELLER) < 1.0
    assert fit(["Zoe Arn's"], AERNI) > fit(["Zoe Arn's"], MUELLER)


def test_each_copy_gets_its_best_student_and_sure_fits_are_sure() -> None:
    found = suggest(
        {10: ["Keller Ben"], 11: ["Anna Muller ."], 12: ["Zoe Arn's", "Zoe Ann's"]}, CLASS
    )
    assert {copy: s.student_id for copy, s in found.items()} == {10: 1, 11: 2, 12: 3}
    assert all(s.sure for s in found.values())


def test_the_copies_together_decide_not_each_copy_alone() -> None:
    # Copy 11's "Muber" fits Noah Huber a little better than Anna Müller, but copy 10 is
    # clearly Noah Huber: together they fit best with Anna Müller on copy 11.
    assert fit(["Muber"], HUBER) > fit(["Muber"], MUELLER)
    found = suggest({10: ["Noah Huber"], 11: ["Muber"]}, [HUBER, MUELLER])
    assert found[10].student_id == HUBER.id
    assert found[11].student_id == MUELLER.id
    assert found[10].sure
    assert not found[11].sure  # Noah Huber fits it better


def test_a_fit_close_to_another_students_is_not_sure() -> None:
    twins = [Student(id=1, first_name="Lea", last_name="Meier"), Student(5, "Lena", "Meier")]
    found = suggest({10: ["Lea Meier"]}, twins)
    assert found[10].student_id == 1
    assert fit(["Lea Meier"], twins[0]) - fit(["Lea Meier"], twins[1]) < MARGIN
    assert not found[10].sure


def test_two_copies_fitting_one_student_make_neither_sure() -> None:
    found = suggest({10: ["Zoe Arni"], 11: ["Zoe Arn"]}, CLASS)
    assert found[10].student_id == AERNI.id
    assert not found[10].sure


def test_a_weak_fit_is_suggested_unsure_and_no_fit_not_at_all() -> None:
    found = suggest({10: ["Conjutnaider"], 11: ["xq"]}, [Student(6, "Lea", "Schneider")])
    assert found[10].student_id == 6
    assert not found[10].sure
    assert 11 not in found


def test_more_copies_than_students_leave_the_worst_fitting_copy_without_one() -> None:
    found = suggest({10: ["Marco Vogel"], 11: ["Ben Keller"]}, [KELLER])
    assert found == {11: found[11]}
    assert found[11].student_id == KELLER.id


def test_nothing_to_match() -> None:
    assert suggest({}, CLASS) == {}
    assert suggest({10: ["Ben Keller"]}, []) == {}


@pytest.mark.parametrize("shape", [(1, 1), (3, 3), (4, 6), (6, 4), (5, 5), (2, 7)])
def test_the_assignment_adds_up_to_the_most_possible(shape: tuple[int, int]) -> None:
    rng = random.Random(sum(shape))
    for _ in range(20):
        rows, columns = shape
        fits = [[round(rng.random(), 2) for _ in range(columns)] for _ in range(rows)]
        pairs = assignment(fits)
        assert len(pairs) == min(rows, columns)
        assert len({r for r, _ in pairs}) == len({c for _, c in pairs}) == len(pairs)
        best: float = max(
            sum(fits[r][c] for r, c in zip(chosen, cols, strict=False))
            for chosen in itertools.permutations(range(rows), min(rows, columns))
            for cols in itertools.permutations(range(columns), min(rows, columns))
            if rows <= columns or list(cols) == sorted(cols)
        )
        assert sum(fits[r][c] for r, c in pairs) == pytest.approx(best)
