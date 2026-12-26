"""The Students step: which student each copy is, its variant, and who was absent."""

import io
from typing import Annotated

from fastapi import APIRouter, Response, status
from PIL import Image
from pydantic import BaseModel, Field

from trace_app.api.deps import DataDirDep, SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.services import matching
from trace_app.services.matching import CopyMatch, Match, Matching, Moved, SetAside, StudentMatch

router = APIRouter(tags=["students of an exam"], responses=ERROR_RESPONSES)

NAME_SIZE: tuple[int, int] = (1000, 400)
"""At most, in pixels: sharp in a row of the matching grid on a high-resolution screen."""


class CopyMatchOut(BaseModel):
    id: int
    number: int
    """Its place among the copies, from 1, as in the page strip ("Copy 3")."""
    form_id: int | None
    """Its variant; None while it isn't chosen (a copy from a mixed stack)."""
    student_id: int | None
    page_ids: list[int]
    """Its pages, in order, without those set aside."""
    own_regions: int
    """Regions for this copy only: they belong to its variant and go when it changes."""
    name_url: str | None
    """The name box cut from the copy, for the teacher only (WebP); None without a name box
    or if the copy lacks its page. Its `v` changes whenever the picture does."""


class StudentMatchOut(BaseModel):
    id: int
    last_name: str
    first_name: str
    left: bool
    """Left the class: offered last."""
    copy_id: int | None
    absent: bool


class MatchingOut(BaseModel):
    name_box: bool
    """The name box is drawn; without it the rows show no names."""
    copies: list[CopyMatchOut]
    """In the order of the page strip."""
    students: list[StudentMatchOut]
    """The exam's class, by name."""


@router.get(path="/exams/{exam_id}/matching")
def get_matching(exam_id: int, session: SessionDep) -> MatchingOut:
    found: Matching = matching.get_matching(session, exam_id)
    return MatchingOut(
        name_box=found.name_box,
        copies=[_copy_out(c) for c in found.copies],
        students=[_student_out(s) for s in found.students],
    )


def _copy_out(found: CopyMatch) -> CopyMatchOut:
    copy = found.copy
    return CopyMatchOut(
        id=copy.id,
        number=found.number,
        form_id=copy.form_id,
        student_id=copy.student_id,
        page_ids=[page.id for page in found.pages],
        own_regions=found.own_regions,
        name_url=None
        if found.name is None
        else f"/api/copies/{copy.id}/name-box?v={found.name.version}",
    )


def _student_out(found: StudentMatch) -> StudentMatchOut:
    student = found.student
    return StudentMatchOut(
        id=student.id,
        last_name=student.last_name,
        first_name=student.first_name,
        left=student.left_at is not None,
        copy_id=found.copy_id,
        absent=found.absent,
    )


@router.get(
    path="/copies/{copy_id}/name-box",
    response_class=Response,
    responses={200: {"content": {"image/webp": {}}}},
)
def name_box(
    copy_id: int, session: SessionDep, data_dir: DataDirDep, v: str | None = None
) -> Response:
    """The copy's name box with a little room around it, nothing blacked out: never sent to
    the AI. With the current `v` (from `name_url`) the browser may keep it."""
    picture = matching.name_picture(session, data_dir, copy_id)
    image: Image.Image = picture.image.copy()
    image.thumbnail(size=NAME_SIZE)
    out = io.BytesIO()
    image.save(fp=out, format="WEBP", quality=80)
    cache: str = "private, max-age=31536000, immutable" if v == picture.version else "no-store"
    return Response(
        content=out.getvalue(), media_type="image/webp", headers={"Cache-Control": cache}
    )


class MatchIn(BaseModel):
    copy_id: int
    student_id: int | None
    """None: the copy has no student any more."""


class MatchesIn(BaseModel):
    matches: Annotated[list[MatchIn], Field(min_length=1)]


class MovedOut(BaseModel):
    """A student taken from one copy for another: that copy is without a student now."""

    student_id: int
    from_copy: int
    to_copy: int


class MatchesOut(BaseModel):
    moved: list[MovedOut]


@router.put(path="/exams/{exam_id}/matches")
def match_copies(exam_id: int, body: MatchesIn, session: SessionDep) -> MatchesOut:
    """Each copy gets its student, in order; all or nothing. A student who has another copy
    moves here (`moved` says from where), and one marked absent isn't any more. 409
    `student_not_in_class` for anyone outside the exam's class."""
    moved: list[Moved] = matching.match_copies(
        session, exam_id, [Match(copy_id=m.copy_id, student_id=m.student_id) for m in body.matches]
    )
    return MatchesOut(moved=[MovedOut(**vars(m)) for m in moved])


class AbsenceIn(BaseModel):
    absent: bool


@router.put(path="/exams/{exam_id}/absences/{student_id}", status_code=status.HTTP_204_NO_CONTENT)
def set_absent(exam_id: int, student_id: int, body: AbsenceIn, session: SessionDep) -> Response:
    """409 `student_has_copy` when marking a student absent who has a copy."""
    matching.set_absent(session, exam_id, student_id, absent=body.absent)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


class VariantIn(BaseModel):
    form_id: int
    drop_regions: bool = False
    """Delete the copy's own regions (they belong to its old variant); without it, 409
    `copy_has_own_regions` if it has any."""


@router.put(path="/copies/{copy_id}/variant", status_code=status.HTTP_204_NO_CONTENT)
def set_variant(copy_id: int, body: VariantIn, session: SessionDep) -> Response:
    matching.set_variant(session, copy_id, body.form_id, drop_regions=body.drop_regions)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


class SetAsideOut(BaseModel):
    """What the copy was: send it to `POST /exams/{id}/copies` to bring it back."""

    page_ids: list[int]
    form_id: int | None
    student_id: int | None


@router.post(path="/copies/{copy_id}/set-aside")
def set_copy_aside(copy_id: int, session: SessionDep) -> SetAsideOut:
    """Not a student's copy: its pages are set aside (as in the page strip) and it goes."""
    gone: SetAside = matching.set_copy_aside(session, copy_id)
    return SetAsideOut(**vars(gone))


class BringBackIn(BaseModel):
    page_ids: Annotated[list[int], Field(min_length=1)]
    form_id: int | None
    student_id: int | None


class CopyIdOut(BaseModel):
    id: int


@router.post(path="/exams/{exam_id}/copies", status_code=status.HTTP_201_CREATED)
def bring_back_copy(exam_id: int, body: BringBackIn, session: SessionDep) -> CopyIdOut:
    """Pages set aside become one copy again (Undo of set-aside), with its variant and
    student if still free. 409 `pages_not_set_aside` or `pages_not_together` if they changed
    meanwhile."""
    copy = matching.bring_back_copy(
        session, exam_id, body.page_ids, form_id=body.form_id, student_id=body.student_id
    )
    return CopyIdOut(id=copy.id)
