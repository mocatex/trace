"""Renders the pages of uploaded scans, one page per item, then splits them into copies."""

from sqlalchemy.orm import Session

from trace_app.db.models.job import Job
from trace_app.domain.json import JSONObject
from trace_app.jobs.handler import Item, JobContext, Plan
from trace_app.services import name_reading, scans

TYPE: str = scans.RENDER_JOB


class RenderScans:
    """The job's uploads are those with its `job_id`; their pages are the items."""

    concurrency: int = 3
    """PDFium renders one page at a time; encoding the images runs in parallel (3: about
    three times as fast)."""

    def plan(self, context: JobContext, session: Session, job: Job) -> Plan:
        total, pending = scans.rendering_plan(session, job_id=job.id)
        return Plan(total=total, pending=list(pending))

    def run_item(self, context: JobContext, job_id: int, payload: JSONObject, item: Item) -> None:
        assert isinstance(item, int)
        scans.render_page(context.session_factory, context.data_dir, page_id=item)

    def finish(self, context: JobContext, session: Session, job: Job) -> None:
        scans.split_into_copies(session, context.data_dir, job_id=job.id)
        if context.read_names and job.exam_id is not None:
            name_reading.start(session, job.exam_id)  # the new copies' names
