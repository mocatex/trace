"""What a student report says around the results, in the exam's language; in German it says
"Sie" or "du" like the AI's feedback (the exam's setting)."""

from dataclasses import dataclass
from datetime import date
from typing import Final

from trace_app.domain.exam_settings import Address, Language


@dataclass(frozen=True)
class Texts:
    provisional: str
    provisional_long: str
    preview: str
    variant: str
    mark: str
    points: str
    of: str
    top_mark: str
    message: str
    exercise: str
    total: str
    no_result: str
    missing: str
    jump: str
    task: str
    answer: str
    answer_alt: str
    no_picture: str
    blank: str
    read: str
    read_hint: str
    grading: str
    feedback: str
    solution: str
    rules_title: str
    rules: tuple[str, ...]
    deadline: str


_EN: Final = Texts(
    provisional="Provisional",
    provisional_long="Provisional, AI-assisted assessment",
    preview="Preview for the teacher: this report hasn't been released.",
    variant="Variant {label}",
    mark="Mark",
    points="Points",
    of="{points} of {max} points",
    top_mark="{top} points or more give a 6.",
    message="Message from your teacher",
    exercise="Exercise",
    total="Total",
    no_result="no result yet",
    missing="Some answers have no result yet, so there is no mark.",
    jump="To exercise {label}",
    task="Task",
    answer="Your answer",
    answer_alt="Your answer to exercise {label}, picture {n}",
    no_picture="This page of your exam wasn't scanned.",
    blank="No answer was found here, so it counts as blank.",
    read="What the AI read",
    read_hint="The AI graded this text. If it misread something important, contest the exercise.",
    grading="How the points came about",
    feedback="Feedback",
    solution="Sample solution",
    rules_title="About this assessment",
    rules=(
        "An AI helped to produce these provisional results, using your teacher's grading "
        "criteria. The AI got your answers without your name.",
        "If you think an exercise was graded wrongly, you can contest it. Your teacher then "
        "grades it again personally, without looking at the first result.",
        "The new result replaces the first one. It can be higher or lower.",
        "You can contest once per exam, with as many exercises as you need.",
    ),
    deadline="You can contest until {date}.",
)

_DE_DU: Final = Texts(
    provisional="Provisorisch",
    provisional_long="Provisorische, KI-gestützte Bewertung",
    preview="Vorschau für die Lehrperson: Dieser Bericht ist noch nicht freigegeben.",
    variant="Variante {label}",
    mark="Note",
    points="Punkte",
    of="{points} von {max} Punkten",
    top_mark="Ab {top} Punkten gibt es eine 6.",
    message="Nachricht deiner Lehrperson",
    exercise="Aufgabe",
    total="Total",
    no_result="noch kein Ergebnis",
    missing="Einige Antworten haben noch kein Ergebnis, darum gibt es noch keine Note.",
    jump="Zu Aufgabe {label}",
    task="Aufgabenstellung",
    answer="Deine Antwort",
    answer_alt="Deine Antwort zu Aufgabe {label}, Bild {n}",
    no_picture="Diese Seite deiner Prüfung wurde nicht gescannt.",
    blank="Hier wurde keine Antwort gefunden, die Aufgabe zählt als leer.",
    read="Was die KI gelesen hat",
    read_hint="Diesen Text hat die KI bewertet. Hat sie etwas Wichtiges falsch gelesen, "
    "fechte die Aufgabe an.",
    grading="So kommen die Punkte zustande",
    feedback="Rückmeldung",
    solution="Musterlösung",
    rules_title="Zu dieser Bewertung",
    rules=(
        "Diese provisorischen Ergebnisse sind mit Hilfe einer KI entstanden, nach den "
        "Bewertungskriterien deiner Lehrperson. Die KI hat deine Antworten ohne deinen Namen "
        "erhalten.",
        "Findest du, dass eine Aufgabe falsch bewertet wurde, kannst du sie anfechten. Deine "
        "Lehrperson bewertet sie dann persönlich neu, ohne das erste Ergebnis anzuschauen.",
        "Das neue Ergebnis ersetzt das erste. Es kann höher oder tiefer sein.",
        "Du kannst pro Prüfung einmal anfechten, dafür so viele Aufgaben wie nötig.",
    ),
    deadline="Du kannst bis {date} anfechten.",
)

_DE_SIE: Final = Texts(
    provisional=_DE_DU.provisional,
    provisional_long=_DE_DU.provisional_long,
    preview=_DE_DU.preview,
    variant=_DE_DU.variant,
    mark=_DE_DU.mark,
    points=_DE_DU.points,
    of=_DE_DU.of,
    top_mark=_DE_DU.top_mark,
    message="Nachricht Ihrer Lehrperson",
    exercise=_DE_DU.exercise,
    total=_DE_DU.total,
    no_result=_DE_DU.no_result,
    missing=_DE_DU.missing,
    jump=_DE_DU.jump,
    task=_DE_DU.task,
    answer="Ihre Antwort",
    answer_alt="Ihre Antwort zu Aufgabe {label}, Bild {n}",
    no_picture="Diese Seite Ihrer Prüfung wurde nicht gescannt.",
    blank=_DE_DU.blank,
    read=_DE_DU.read,
    read_hint="Diesen Text hat die KI bewertet. Hat sie etwas Wichtiges falsch gelesen, "
    "fechten Sie die Aufgabe an.",
    grading=_DE_DU.grading,
    feedback=_DE_DU.feedback,
    solution=_DE_DU.solution,
    rules_title=_DE_DU.rules_title,
    rules=(
        "Diese provisorischen Ergebnisse sind mit Hilfe einer KI entstanden, nach den "
        "Bewertungskriterien Ihrer Lehrperson. Die KI hat Ihre Antworten ohne Ihren Namen "
        "erhalten.",
        "Finden Sie, dass eine Aufgabe falsch bewertet wurde, können Sie sie anfechten. Ihre "
        "Lehrperson bewertet sie dann persönlich neu, ohne das erste Ergebnis anzuschauen.",
        "Das neue Ergebnis ersetzt das erste. Es kann höher oder tiefer sein.",
        "Sie können pro Prüfung einmal anfechten, dafür so viele Aufgaben wie nötig.",
    ),
    deadline="Sie können bis {date} anfechten.",
)

_MONTHS: Final[tuple[str, ...]] = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def texts_for(language: Language, address: Address) -> Texts:
    if language == "en":
        return _EN
    return _DE_DU if address == "du" else _DE_SIE


def date_text(day: date, language: Language) -> str:
    """ "27.10.2026"; in English "27 October 2026", which nobody reads as month first."""
    if language == "en":
        return f"{day.day} {_MONTHS[day.month - 1]} {day.year}"
    return f"{day:%d.%m.%Y}"
