"""Every job type TRACE knows, by the name stored in `Job.type`."""

from collections.abc import Mapping

from trace_app.jobs import (
    demo,
    exam_import,
    grade_answers,
    import_drafts,
    read_names,
    regrade_answer,
    regrade_exercise,
    render_scans,
)
from trace_app.jobs.handler import JobHandler

HANDLERS: Mapping[str, JobHandler] = {
    demo.TYPE: demo.DemoJob(),
    render_scans.TYPE: render_scans.RenderScans(),
    read_names.TYPE: read_names.ReadNames(),
    grade_answers.TYPE: grade_answers.GradeAnswers(),
    regrade_answer.TYPE: regrade_answer.RegradeAnswer(),
    regrade_exercise.TYPE: regrade_exercise.RegradeExercise(),
    exam_import.TYPE: exam_import.ImportExercises(),
    import_drafts.TYPE: import_drafts.DraftExercises(),
    import_drafts.REQUESTED_TYPE: import_drafts.RequestedDrafts(),
}
