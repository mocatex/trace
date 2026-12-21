"""Reading a pasted list of students: "Lastname, Firstname" per line, or rows copied from
Excel or Numbers (columns: last name, first name, optional student number)."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal

from trace_app.domain.names import clean, student_key

type ProblemReason = Literal["format", "duplicate_in_list", "already_in_class"]


@dataclass(frozen=True)
class ListedStudent:
    line: int
    last_name: str
    first_name: str
    student_number: str | None


@dataclass(frozen=True)
class ListProblem:
    line: int
    text: str
    reason: ProblemReason


@dataclass(frozen=True)
class StudentList:
    students: list[ListedStudent] = field(default_factory=list)
    """Students to add, in the order of the list."""
    problems: list[ListProblem] = field(default_factory=list)
    """Lines that are skipped, with the reason."""


def parse_student_list(text: str, existing: Iterable[tuple[str, str]] = ()) -> StudentList:
    """`existing`: (last name, first name) of the students already in the class."""
    result = StudentList()
    seen: set[tuple[str, str]] = {
        student_key(last_name=last, first_name=first) for last, first in existing
    }
    in_class: set[tuple[str, str]] = set(seen)
    for number, line in enumerate(iterable=text.splitlines(), start=1):
        if not line.strip():
            continue
        listed: ListedStudent | None = _read_line(number=number, line=line)
        if listed is None:
            result.problems.append(ListProblem(line=number, text=line.strip(), reason="format"))
            continue
        key: tuple[str, str] = student_key(last_name=listed.last_name, first_name=listed.first_name)
        if key in seen:
            reason = "already_in_class" if key in in_class else "duplicate_in_list"
            result.problems.append(ListProblem(line=number, text=line.strip(), reason=reason))
            continue
        seen.add(key)
        result.students.append(listed)
    return result


def _read_line(number: int, line: str) -> ListedStudent | None:
    """One line: "Lastname, Firstname" or tab-separated columns. None if it isn't either."""
    fields: list[str] = [clean(text=f) for f in line.split(sep="\t" if "\t" in line else ",")]
    while fields and not fields[-1]:  # copied rows often end with empty columns
        fields.pop()
    if len(fields) not in (2, 3) or not fields[0] or not fields[1]:
        return None
    return ListedStudent(
        line=number,
        last_name=fields[0],
        first_name=fields[1],
        student_number=fields[2] if len(fields) == 3 else None,
    )
