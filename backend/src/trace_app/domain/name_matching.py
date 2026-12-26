"""Which student a copy belongs to, from what the name reader read on it (spec §4.4).

Students write their name in many ways: "Anna Müller", "Müller Anna", "Anna", "MÜLLER",
"Anna M.". Each of the reader's guesses is compared with each of these forms of each student's
name; the best fit counts. Then every copy gets a different student, so that together they fit
best (the Hungarian method): a student whose name only one copy fits well goes to that copy,
even where another copy fits them a little too.

A suggestion is sure only if it fits well, and no other student fits the copy almost as well,
and no other copy fits the student almost as well. Tested on the teacher's handwriting (M6):
a sure suggestion was never wrong.
"""

import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from rapidfuzz import fuzz

SURE: Final[float] = 0.6
"""A fit at least this good (1: the same letters) can be sure."""
MARGIN: Final[float] = 0.1
"""How much better than every other student (and copy) a sure fit must be."""
FLOOR: Final[float] = 0.4
"""Below this, the copy gets no suggestion at all: nothing fits."""
_LATER_GUESS: Final[float] = 0.03
"""Each later guess of the reader counts this much less than the one before."""
_LABELS: Final[frozenset[str]] = frozenset({"name", "vorname", "nachname"})
"""Printed words the reader may read along with the name."""


@dataclass(frozen=True)
class Student:
    id: int
    first_name: str
    last_name: str


@dataclass(frozen=True)
class Suggestion:
    student_id: int
    fit: float
    """0 to 1: how well the student's name fits what was read."""
    sure: bool


def fold(text: str) -> str:
    """Lower case, umlauts and accents as plain letters (Zoë Ärni → zoe arni), only letters
    and single spaces."""
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join("".join(c if c.isalpha() else " " for c in text).split())


def forms(first_name: str, last_name: str) -> list[str]:
    """The ways a student may write their name, folded."""
    first, last = fold(first_name), fold(last_name)
    if not first or not last:
        return [first or last]
    found: list[str] = [
        f"{first} {last}",
        f"{last} {first}",
        first,
        last,
        f"{first} {last[0]}",
        f"{last} {first[0]}",
    ]
    given: str = first.split()[0]
    if given != first:  # "Anna Lena": also just "Anna"
        found += [f"{given} {last}", f"{last} {given}", given]
    return found


def fit(guesses: Sequence[str], student: Student) -> float:
    """How well the best of the reader's guesses fits one of the student's forms (0 to 1)."""
    best: float = 0.0
    written: list[str] = forms(student.first_name, student.last_name)
    for rank, guess in enumerate(guesses):
        words: list[str] = [w for w in fold(guess).split() if w not in _LABELS]
        if words:
            read: str = " ".join(words)
            score: float = max(fuzz.ratio(read, form) for form in written) / 100
            best = max(best, score * (1 - _LATER_GUESS * rank))
    return best


def suggest(
    readings: Mapping[int, Sequence[str]], students: Sequence[Student]
) -> dict[int, Suggestion]:
    """For each copy (by id, with the reader's guesses), its student among `students`, each
    student at most once. A copy gets no suggestion if no student is left for it, or if
    nothing fits."""
    copies: list[int] = list(readings)
    if not copies or not students:
        return {}
    fits: list[list[float]] = [[fit(readings[c], s) for s in students] for c in copies]
    suggestions: dict[int, Suggestion] = {}
    for row, column in assignment(fits):
        score: float = fits[row][column]
        if score < FLOOR:
            continue
        other_students: float = max(
            (f for j, f in enumerate(fits[row]) if j != column), default=0.0
        )
        other_copies: float = max(
            (fits[i][column] for i in range(len(copies)) if i != row), default=0.0
        )
        sure: bool = score >= SURE and score - max(other_students, other_copies) >= MARGIN
        suggestions[copies[row]] = Suggestion(
            student_id=students[column].id, fit=round(score, 3), sure=sure
        )
    return suggestions


def assignment(fits: Sequence[Sequence[float]]) -> list[tuple[int, int]]:
    """(row, column) pairs, each row and each column at most once, as many as possible, whose
    fits add up to the most (the Hungarian method, O(n³); a class has about 25 students)."""
    rows, columns = len(fits), len(fits[0]) if fits else 0
    if rows == 0 or columns == 0:
        return []
    if rows > columns:
        return [(r, c) for c, r in assignment([list(col) for col in zip(*fits, strict=True)])]
    # rows ≤ columns: every row gets a column; costs are the fits turned around
    cost: list[list[float]] = [[-f for f in row] for row in fits]
    state = _Potentials(rows, columns)
    for row in range(1, rows + 1):
        state.place(row, cost)
    return sorted((state.owner[j] - 1, j - 1) for j in range(1, columns + 1) if state.owner[j])


class _Potentials:
    """The Hungarian method's state: a potential per row and column, and each column's row
    (1-based, 0: none). Rows are placed one by one along a shortest augmenting path."""

    def __init__(self, rows: int, columns: int) -> None:
        self.u: list[float] = [0.0] * (rows + 1)
        self.v: list[float] = [0.0] * (columns + 1)
        self.owner: list[int] = [0] * (columns + 1)
        self.way: list[int] = [0] * (columns + 1)
        self.columns: int = columns

    def place(self, row: int, cost: Sequence[Sequence[float]]) -> None:
        self.owner[0] = row
        free: int = 0
        least: list[float] = [float("inf")] * (self.columns + 1)
        used: list[bool] = [False] * (self.columns + 1)
        while True:
            used[free] = True
            free = self._step(cost, free, least, used)
            if self.owner[free] == 0:
                break
        while free:
            previous: int = self.way[free]
            self.owner[free] = self.owner[previous]
            free = previous

    def _step(
        self, cost: Sequence[Sequence[float]], free: int, least: list[float], used: list[bool]
    ) -> int:
        """Grows the path from column `free` by one column: the nearest one not used yet."""
        current: int = self.owner[free]
        delta: float = float("inf")
        nearest: int = 0
        for j in range(1, self.columns + 1):
            if used[j]:
                continue
            reduced: float = cost[current - 1][j - 1] - self.u[current] - self.v[j]
            if reduced < least[j]:
                least[j] = reduced
                self.way[j] = free
            if least[j] < delta:
                delta, nearest = least[j], j
        for j in range(self.columns + 1):
            if used[j]:
                self.u[self.owner[j]] += delta
                self.v[j] -= delta
            else:
                least[j] -= delta
        return nearest
