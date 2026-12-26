"""Reads the copies' name boxes, one copy per item, then fills in the sure matches
(services/name_reading.py). The first time, the first item downloads the model."""

from sqlalchemy.orm import Session

from trace_app.db.models.job import Job
from trace_app.domain.json import JSONObject
from trace_app.jobs.handler import Item, JobContext, Plan
from trace_app.services import name_reading
from trace_app.services.name_reading import ReaderFactory

TYPE: str = name_reading.READ_JOB


class ReadNames:
    concurrency: int = 1
    """onnxruntime uses every core for one name already."""

    def __init__(self, reader: ReaderFactory = name_reading.default_reader) -> None:
        self._reader: ReaderFactory = reader

    def plan(self, context: JobContext, session: Session, job: Job) -> Plan:
        assert job.exam_id is not None
        pending: list[int] = name_reading.to_read(session, job.exam_id)
        return Plan(total=len(pending), pending=list(pending))

    def run_item(self, context: JobContext, job_id: int, payload: JSONObject, item: Item) -> None:
        assert isinstance(item, int)
        name_reading.read_copy(context.session_factory, context.data_dir, self._reader, item)

    def finish(self, context: JobContext, session: Session, job: Job) -> None:
        assert job.exam_id is not None
        name_reading.fill_sure(session, job.exam_id)
