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
    final_long: str
    regraded: str
    your_reason: str
    before: str
    reply: str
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
    read_hint_final: str
    grading: str
    feedback: str
    solution: str
    rules_title: str
    rules: tuple[str, ...]
    final_rules: tuple[str, ...]
    deadline: str
    no_deadline: str
    too_late: str
    contest: str
    contest_this: str
    contest_hint: str
    needs_browser: str
    reason: str
    reason_hint: str
    reason_missing: str
    chosen_one: str
    chosen: str
    check: str
    check_title: str
    check_hint: str
    none_chosen: str
    hand_in_title: str
    hand_in: str
    """The default for where the file goes; the teacher can word it differently per exam."""
    create: str
    created: str
    copy: str
    copied: str
    copy_by_hand: str
    close: str


_EN: Final = Texts(
    provisional="Provisional",
    provisional_long="Provisional, AI-assisted assessment",
    final_long="Final assessment, AI-assisted",
    regraded="Graded again",
    your_reason="Why you contested this exercise",
    before="In the first report: {points} of {max} points.",
    reply="Your teacher's answer",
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
    read_hint_final="The AI graded this text.",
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
    final_rules=(
        "An AI helped to produce these results, using your teacher's grading criteria. The AI "
        "got your answers without your name.",
        "Your teacher graded contested exercises again personally, without looking at the first "
        "result. The new result replaces the first one.",
        "This is the final result. It replaces the provisional report.",
    ),
    deadline="You can contest until {date}.",
    no_deadline="Your teacher will tell you until when you can contest.",
    too_late="The deadline was on {date}. You can still create the file, but your teacher "
    "decides whether it counts.",
    contest="Contest",
    contest_this="Contest this exercise",
    contest_hint='Do you think an exercise was graded wrongly? Tick it under "Contest".',
    needs_browser="To contest an exercise, download this file and open it in a browser such as "
    "Chrome, Edge, Firefox or Safari.",
    reason="What was graded wrongly in exercise {label}?",
    reason_hint="Say briefly what your teacher should look at, in at least {n} letters. "
    "Your teacher reads every exercise on its own, without your other explanations: write "
    'everything here, not "same as above".',
    reason_missing="Please give a reason with at least {n} letters.",
    chosen_one="1 exercise chosen",
    chosen="{n} exercises chosen",
    check="Check and create the file",
    check_title="Contest exercises",
    check_hint="Check your choice. You can still add or remove exercises. The new result "
    "replaces the first one and can be higher or lower. You can contest only once.",
    none_chosen="Choose at least one exercise.",
    hand_in_title="Where to hand it in",
    hand_in="Upload the file to the assignment in Teams.",
    create="Create the file",
    created="The file {file} was created, usually in your downloads. It isn't handed in yet.",
    copy="Copy as text instead",
    copied="Copied. Paste the text where you would hand in the file, without changing it.",
    copy_by_hand="Select the whole text below and copy it, without changing it.",
    close="Close",
)

_DE_DU: Final = Texts(
    provisional="Provisorisch",
    provisional_long="Provisorische, KI-gestützte Bewertung",
    final_long="Endgültige, KI-gestützte Bewertung",
    regraded="Neu bewertet",
    your_reason="Warum du diese Aufgabe angefochten hast",
    before="Im ersten Bericht: {points} von {max} Punkten.",
    reply="Antwort deiner Lehrperson",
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
    read_hint_final="Diesen Text hat die KI bewertet.",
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
    final_rules=(
        "Diese Ergebnisse sind mit Hilfe einer KI entstanden, nach den Bewertungskriterien "
        "deiner Lehrperson. Die KI hat deine Antworten ohne deinen Namen erhalten.",
        "Angefochtene Aufgaben hat deine Lehrperson persönlich neu bewertet, ohne das erste "
        "Ergebnis anzuschauen. Das neue Ergebnis ersetzt das erste.",
        "Das ist das endgültige Ergebnis. Es ersetzt den provisorischen Bericht.",
    ),
    deadline="Du kannst bis {date} anfechten.",
    no_deadline="Deine Lehrperson sagt dir, bis wann du anfechten kannst.",
    too_late="Die Frist war am {date}. Du kannst die Datei noch erstellen, aber deine "
    "Lehrperson entscheidet, ob sie zählt.",
    contest="Anfechten",
    contest_this="Diese Aufgabe anfechten",
    contest_hint="Findest du, eine Aufgabe wurde falsch bewertet? Wähle sie bei «Anfechten» aus.",
    needs_browser="Um eine Aufgabe anzufechten, lade diese Datei herunter und öffne sie "
    "in einem Browser wie Chrome, Edge, Firefox oder Safari.",
    reason="Was wurde bei Aufgabe {label} falsch bewertet?",
    reason_hint="Schreibe kurz, was deine Lehrperson anschauen soll, mit mindestens "
    "{n} Buchstaben. Sie liest jede Aufgabe einzeln, ohne deine anderen Begründungen: Schreibe "
    "alles hier hin, nicht «wie oben».",
    reason_missing="Bitte gib einen Grund mit mindestens {n} Buchstaben an.",
    chosen_one="1 Aufgabe ausgewählt",
    chosen="{n} Aufgaben ausgewählt",
    check="Prüfen und Datei erstellen",
    check_title="Aufgaben anfechten",
    check_hint="Prüfe deine Auswahl. Du kannst noch Aufgaben hinzufügen oder entfernen. Das "
    "neue Ergebnis ersetzt das erste und kann höher oder tiefer sein. Du kannst nur einmal "
    "anfechten.",
    none_chosen="Wähle mindestens eine Aufgabe aus.",
    hand_in_title="Wo abgeben?",
    hand_in="Lade die Datei beim Auftrag in Teams hoch.",
    create="Datei erstellen",
    created="Die Datei {file} wurde erstellt, meist bei den Downloads. Sie ist noch nicht "
    "abgegeben.",
    copy="Stattdessen als Text kopieren",
    copied="Kopiert. Füge den Text dort ein, wo du die Datei abgeben würdest, ohne ihn zu ändern.",
    copy_by_hand="Markiere den ganzen Text unten und kopiere ihn, ohne ihn zu ändern.",
    close="Schliessen",
)

_DE_SIE: Final = Texts(
    provisional=_DE_DU.provisional,
    provisional_long=_DE_DU.provisional_long,
    final_long=_DE_DU.final_long,
    regraded=_DE_DU.regraded,
    your_reason="Warum Sie diese Aufgabe angefochten haben",
    before=_DE_DU.before,
    reply="Antwort Ihrer Lehrperson",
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
    read_hint_final=_DE_DU.read_hint_final,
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
    final_rules=(
        "Diese Ergebnisse sind mit Hilfe einer KI entstanden, nach den Bewertungskriterien "
        "Ihrer Lehrperson. Die KI hat Ihre Antworten ohne Ihren Namen erhalten.",
        "Angefochtene Aufgaben hat Ihre Lehrperson persönlich neu bewertet, ohne das erste "
        "Ergebnis anzuschauen. Das neue Ergebnis ersetzt das erste.",
        "Das ist das endgültige Ergebnis. Es ersetzt den provisorischen Bericht.",
    ),
    deadline="Sie können bis {date} anfechten.",
    no_deadline="Ihre Lehrperson sagt Ihnen, bis wann Sie anfechten können.",
    too_late="Die Frist war am {date}. Sie können die Datei noch erstellen, aber Ihre "
    "Lehrperson entscheidet, ob sie zählt.",
    contest="Anfechten",
    contest_this="Diese Aufgabe anfechten",
    contest_hint="Finden Sie, eine Aufgabe wurde falsch bewertet? "
    "Wählen Sie sie bei «Anfechten» aus.",
    needs_browser="Um eine Aufgabe anzufechten, laden Sie diese Datei herunter und öffnen Sie sie "
    "in einem Browser wie Chrome, Edge, Firefox oder Safari.",
    reason="Was wurde bei Aufgabe {label} falsch bewertet?",
    reason_hint="Schreiben Sie kurz, was Ihre Lehrperson anschauen soll, mit mindestens "
    "{n} Buchstaben. Sie liest jede Aufgabe einzeln, ohne Ihre anderen Begründungen: Schreiben "
    "Sie alles hier hin, nicht «wie oben».",
    reason_missing="Bitte geben Sie einen Grund mit mindestens {n} Buchstaben an.",
    chosen_one="1 Aufgabe ausgewählt",
    chosen="{n} Aufgaben ausgewählt",
    check="Prüfen und Datei erstellen",
    check_title="Aufgaben anfechten",
    check_hint="Prüfen Sie Ihre Auswahl. Sie können noch Aufgaben hinzufügen oder entfernen. Das "
    "neue Ergebnis ersetzt das erste und kann höher oder tiefer sein. Sie können nur einmal "
    "anfechten.",
    none_chosen="Wählen Sie mindestens eine Aufgabe aus.",
    hand_in_title="Wo abgeben?",
    hand_in="Laden Sie die Datei beim Auftrag in Teams hoch.",
    create="Datei erstellen",
    created="Die Datei {file} wurde erstellt, meist bei den Downloads. Sie ist noch nicht "
    "abgegeben.",
    copy="Stattdessen als Text kopieren",
    copied="Kopiert. Fügen Sie den Text dort ein, wo Sie die Datei abgeben würden, "
    "ohne ihn zu ändern.",
    copy_by_hand="Markieren Sie den ganzen Text unten und kopieren Sie ihn, ohne ihn zu ändern.",
    close="Schliessen",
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
