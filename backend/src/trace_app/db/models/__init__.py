"""All ORM models. Each model module is imported here, so Alembic sees every table."""

from trace_app.db.models.absence import Absence
from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.audit import AuditEvent
from trace_app.db.models.calibration import CalibrationExample
from trace_app.db.models.cohort import CohortObservation, CohortPass
from trace_app.db.models.course import Course, Module
from trace_app.db.models.evaluation import ReferencePoints
from trace_app.db.models.exam import (
    Exam,
    ExamForm,
    Exercise,
    ExerciseNote,
    Figure,
    RubricVersion,
)
from trace_app.db.models.exercise_import import ExerciseImport
from trace_app.db.models.grading import AIGrade, LLMCall
from trace_app.db.models.job import Job
from trace_app.db.models.name_reading import NameReading
from trace_app.db.models.region import Region
from trace_app.db.models.report import Report
from trace_app.db.models.review import HumanGrade, ReviewItem
from trace_app.db.models.scan import Page, Submission, Upload
from trace_app.db.models.school_class import SchoolClass, Student
from trace_app.db.models.setting import Setting
from trace_app.db.models.trash import TrashEntry
from trace_app.db.models.veto import VetoItem

__all__: list[str] = [
    "AIGrade",
    "Absence",
    "AnswerSheet",
    "AuditEvent",
    "CalibrationExample",
    "CohortObservation",
    "CohortPass",
    "Course",
    "Exam",
    "ExamForm",
    "Exercise",
    "ExerciseImport",
    "ExerciseNote",
    "Figure",
    "HumanGrade",
    "Job",
    "LLMCall",
    "Module",
    "NameReading",
    "Page",
    "ReferencePoints",
    "Region",
    "Report",
    "ReviewItem",
    "RubricVersion",
    "SchoolClass",
    "Setting",
    "Student",
    "Submission",
    "TrashEntry",
    "Upload",
    "VetoItem",
]
