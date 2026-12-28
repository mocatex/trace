"""AI imports of exercises from blank exam material (M8 step 5, spec §4.1)."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, File, UploadFile, status
from pydantic import BaseModel, computed_field

from trace_app.api.deps import DataDirDep, SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.jobs import JobOut
from trace_app.domain import markdown
from trace_app.ingestion.exam_material import FileKind
from trace_app.services import exam_import, import_drafts
from trace_app.services.exam_import import ImportUpload, ImportView

router = APIRouter(tags=["exercises"], responses=ERROR_RESPONSES)


class ImportFileOut(BaseModel):
    name: str
    kind: FileKind
    pages: int
    """Pages it adds (0 for a text or Word file)."""
    bytes: int


class ImportNoteOut(BaseModel):
    """For the teacher, about the whole import. `ai`: the AI's own words (`text`).
    `label_taken`: the printed `label` was taken, the exercise is now `now`.
    `figure_left_out`: figure `name` of exercise `label` couldn't be used."""

    code: Literal["ai", "label_taken", "figure_left_out"]
    text: str = ""
    label: str = ""
    now: str = ""
    name: str = ""

    @computed_field
    @property
    def text_html(self) -> str:
        """`text` as HTML (the AI writes Markdown)."""
        return markdown.to_html(text=self.text) if self.text else ""


class ImportOut(BaseModel):
    id: int
    form_id: int
    created_at: datetime
    files: list[ImportFileOut]
    """In upload order."""
    job: JobOut | None
    """Pass 1, reading the material; its `error` says why an import failed."""
    draft_job: JobOut | None
    """Pass 2, per exercise its rubric draft and checks (the exercises' `ai_draft` say which
    are done or failed); None until pass 1 is done."""
    finished_at: datetime | None
    """When its exercises were created."""
    model: str | None
    exercise_ids: list[int]
    """The exercises it created that still exist, in their order."""
    notes: list[ImportNoteOut]


@router.post(path="/forms/{form_id}/imports", status_code=status.HTTP_201_CREATED)
def start_import(
    form_id: int,
    files: Annotated[
        list[UploadFile],
        File(description="Blank exam material: PDF, PNG, JPEG, WebP, .tex, .md, .txt, .docx"),
    ],
    session: SessionDep,
    data_dir: DataDirDep,
) -> ImportOut:
    """Only in setup; one import per exam at a time. A job reads the material with the AI
    (the model chosen for preparing) and adds the exercises it finds after the form's own."""
    record = exam_import.start_import(
        session,
        data_dir,
        form_id,
        files=[ImportUpload(name=file.filename or "", content=file.file) for file in files],
    )
    return _out(exam_import.get_import(session, record.id))


@router.get(path="/forms/{form_id}/imports")
def list_imports(form_id: int, session: SessionDep) -> list[ImportOut]:
    """The newest first."""
    return [_out(view) for view in exam_import.get_imports(session, form_id)]


@router.get(path="/imports/{import_id}")
def get_import(import_id: int, session: SessionDep) -> ImportOut:
    return _out(exam_import.get_import(session, import_id))


@router.delete(path="/imports/{import_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_import(import_id: int, session: SessionDep, data_dir: DataDirDep) -> None:
    """The import with its files and the exercises it created. Its waiting jobs are
    cancelled; 409 `import_running` while the AI is working."""
    exam_import.remove_import(session, data_dir, import_id)


@router.post(path="/imports/{import_id}/drafts")
def redo_drafts(import_id: int, session: SessionDep) -> ImportOut:
    """Pass 2 again for the exercises whose rubric draft failed (or whose job was cancelled);
    409 `import_nothing_to_redo` if there are none, `import_running` while it runs."""
    import_drafts.redo_drafts(session, import_id)
    return _out(exam_import.get_import(session, import_id))


def _out(view: ImportView) -> ImportOut:
    record = view.record
    return ImportOut(
        id=record.id,
        form_id=record.form_id,
        created_at=record.created_at,
        files=[ImportFileOut.model_validate(obj=file) for file in record.files],
        job=None if view.job is None else JobOut.model_validate(obj=view.job),
        draft_job=None if view.draft_job is None else JobOut.model_validate(obj=view.draft_job),
        finished_at=record.finished_at,
        model=record.model,
        exercise_ids=view.exercise_ids,
        notes=[ImportNoteOut.model_validate(obj=note) for note in record.notes],
    )
