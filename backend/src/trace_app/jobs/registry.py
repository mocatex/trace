"""Every job type TRACE knows, by the name stored in `Job.type`."""

from collections.abc import Mapping

from trace_app.jobs import demo
from trace_app.jobs.handler import JobHandler

HANDLERS: Mapping[str, JobHandler] = {
    demo.TYPE: demo.DemoJob(),
}
