"""The teacher's own points of an evaluation exam as a CSV file (M9 step 1, spec §4.11).

One row per student: the name (last and first name in two columns, or in one), then one
column per exercise with the points; an empty cell: not graded. A variant exam has a column
per variant and exercise ("A 1", "A 2", "B 1", …): each student fills only their variant's.
Columns TRACE doesn't know (a total, the mark) are ignored.

Files from Excel come with semicolons, from other tools with commas or tabs; points with a
decimal point or a decimal comma; in UTF-8 or Excel's own encoding (Windows-1252). All are
read.
"""

import csv
import io
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Final, Literal

from trace_app.domain.names import clean, fold
from trace_app.domain.points import points_text

type ProblemReason = Literal[
    "no_header",
    "no_name_column",
    "no_exercise_column",
    "no_name",
    "not_a_number",
    "too_many_points",
    "too_many_decimals",
    "two_variants",
]

_LAST_NAME: Final[frozenset[str]] = frozenset(
    {"nachname", "familienname", "last name", "lastname", "surname", "family name"}
)
_FIRST_NAME: Final[frozenset[str]] = frozenset({"vorname", "first name", "firstname"})
_FULL_NAME: Final[frozenset[str]] = frozenset({"name", "schuler", "schulerin", "student"})
_DELIMITERS: Final[str] = ";,\t"


@dataclass(frozen=True)
class PointsColumn:
    """An exercise as the file names it."""

    exercise_id: int
    heading: str
    """ "1", "2a"; with variants "A 1"."""
    form_id: int
    max_points: Decimal


@dataclass(frozen=True)
class PointsRow:
    line: int
    name: str
    """As written: "Müller Anna", or "Müller, Anna" from two columns."""
    points: dict[int, Decimal]
    """By exercise id; exercises without points (empty cells) are missing."""


@dataclass(frozen=True)
class PointsProblem:
    line: int
    reason: ProblemReason
    column: str | None = None
    """The exercise's heading, for problems with one cell."""
    text: str = ""
    """What the cell (or line) says."""


@dataclass(frozen=True)
class PointsFile:
    rows: list[PointsRow] = field(default_factory=list)
    problems: list[PointsProblem] = field(default_factory=list)
    """Any problem: the file must be fixed and uploaded again; nothing is saved."""
    ignored: list[str] = field(default_factory=list)
    """Headings of columns that are neither a name nor an exercise (e.g. "Total")."""
    missing: list[str] = field(default_factory=list)
    """Exercises without a column."""


def decode(raw: bytes) -> str:
    """UTF-8 (with or without Excel's byte order mark), else Windows-1252, Excel's own."""
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252")


def headings(columns: Sequence[PointsColumn]) -> list[str]:
    return [column.heading for column in columns]


def template(
    columns: Sequence[PointsColumn],
    students: Sequence[tuple[str, str]],
    points: dict[tuple[int, int], Decimal],
    student_ids: Sequence[int],
    german: bool,
) -> str:
    """The file to fill in: one row per student (`students`: last and first name, in the
    order of `student_ids`) with any points already given, semicolons as Excel in
    Switzerland and Germany writes them, and a byte order mark so Excel reads the umlauts."""
    lines: list[list[str]] = [
        ["Nachname", "Vorname"] if german else ["Last name", "First name"],
    ]
    lines[0] += headings(columns)
    for (last, first), student_id in zip(students, student_ids, strict=True):
        cells: list[str] = [last, first]
        for column in columns:
            given: Decimal | None = points.get((student_id, column.exercise_id))
            cells.append(points_text(given) if given is not None else "")
        lines.append(cells)
    out = io.StringIO()
    csv.writer(out, delimiter=";", lineterminator="\r\n").writerows(lines)
    return "\ufeff" + out.getvalue()  # the byte order mark


def parse_points_file(text: str, columns: Sequence[PointsColumn]) -> PointsFile:
    """The rows of the file, each with the points it gives; problems with their line (1: the
    heading). `columns`: the exam's exercises, as the file may name them."""
    lines: list[list[str]] = [
        [clean(cell) for cell in row]
        for row in csv.reader(text.splitlines(), delimiter=_delimiter(text))
    ]
    first: int = next((i for i, row in enumerate(lines) if any(row)), -1)
    if first < 0:
        return PointsFile(problems=[PointsProblem(line=1, reason="no_header")])
    return _Reader(columns=columns, heading=lines[first], first_line=first + 1).read(
        lines[first + 1 :]
    )


def _delimiter(text: str) -> str:
    """The separator the heading line uses most."""
    head: str = next((line for line in text.splitlines() if line.strip()), "")
    return max(_DELIMITERS, key=head.count)


def _name_key(heading: str) -> str:
    return " ".join(fold(text=heading.replace("_", " ").replace("-", " ")).split())


class _Reader:
    def __init__(
        self, columns: Sequence[PointsColumn], heading: list[str], first_line: int
    ) -> None:
        self.line_of_heading: int = first_line
        by_heading: dict[str, PointsColumn] = {fold(text=c.heading): c for c in columns}
        self.last: int | None = None
        self.first: int | None = None
        self.full: int | None = None
        self.exercises: dict[int, PointsColumn] = {}
        self.ignored: list[str] = []
        for index, cell in enumerate(heading):
            key: str = _name_key(cell)
            if key in _LAST_NAME and self.last is None:
                self.last = index
            elif key in _FIRST_NAME and self.first is None:
                self.first = index
            elif key in _FULL_NAME and self.full is None:
                self.full = index
            elif fold(text=cell) in by_heading and by_heading[fold(text=cell)] not in (
                self.exercises.values()
            ):
                self.exercises[index] = by_heading[fold(text=cell)]
            elif cell:
                self.ignored.append(cell)
        found: set[int] = {c.exercise_id for c in self.exercises.values()}
        self.missing: list[str] = [c.heading for c in columns if c.exercise_id not in found]

    def read(self, rows: list[list[str]]) -> PointsFile:
        result = PointsFile(ignored=self.ignored, missing=self.missing)
        if self.last is None and self.first is None and self.full is None:
            result.problems.append(
                PointsProblem(line=self.line_of_heading, reason="no_name_column")
            )
        if not self.exercises:
            result.problems.append(
                PointsProblem(line=self.line_of_heading, reason="no_exercise_column")
            )
        if result.problems:
            return result
        for offset, cells in enumerate(rows, start=1):
            if any(cells):
                self._row(line=self.line_of_heading + offset, cells=cells, into=result)
        return result

    def _cell(self, cells: list[str], index: int | None) -> str:
        return cells[index] if index is not None and index < len(cells) else ""

    def _row(self, line: int, cells: list[str], into: PointsFile) -> None:
        name: str = self._name(cells)
        points: dict[int, Decimal] = {}
        forms: set[int] = set()
        problems: list[PointsProblem] = []
        for index, column in self.exercises.items():
            text: str = self._cell(cells, index)
            if not text:
                continue
            value: Decimal | PointsProblem = _points(text, column, line)
            if isinstance(value, PointsProblem):
                problems.append(value)
            else:
                points[column.exercise_id] = value
                forms.add(column.form_id)
        if not points and not problems:
            return  # a student without points yet, or a total line: nothing to read
        if not name:
            problems.insert(0, PointsProblem(line=line, reason="no_name", text=";".join(cells)))
        if len(forms) > 1:
            problems.append(PointsProblem(line=line, reason="two_variants", text=name))
        into.problems.extend(problems)
        if not problems:
            into.rows.append(PointsRow(line=line, name=name, points=points))

    def _name(self, cells: list[str]) -> str:
        last: str = self._cell(cells, self.last)
        first: str = self._cell(cells, self.first)
        if last or first:
            return clean(f"{last} {first}")
        return self._cell(cells, self.full)


def _points(text: str, column: PointsColumn, line: int) -> Decimal | PointsProblem:
    try:
        value = Decimal(text.replace(",", ".").replace("'", ""))
    except InvalidOperation:
        value = None
    if value is None or not value.is_finite() or value < 0:
        return PointsProblem(line=line, reason="not_a_number", column=column.heading, text=text)
    # The maximum first: rounding a huge number ("1e30") to two places fails.
    if value > column.max_points:
        return PointsProblem(line=line, reason="too_many_points", column=column.heading, text=text)
    if value != value.quantize(Decimal("0.01")):
        return PointsProblem(
            line=line, reason="too_many_decimals", column=column.heading, text=text
        )
    return value
