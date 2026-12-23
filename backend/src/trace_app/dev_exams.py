"""Made-up exercises and rubrics for the test data (dev_data.py): Java basics for m319, in
German, like a real exam. Created through the services, like everything in the test data."""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from trace_app import dev_figures
from trace_app.db.models.exam import Exercise
from trace_app.domain.rubric import FOLLOW_ON_DEFAULT, Rubric
from trace_app.services import exercises, figures
from trace_app.storage.data_dir import DataDir

FOLLOW_ON: str = FOLLOW_ON_DEFAULT["de"]


@dataclass(frozen=True)
class DevFigure:
    file_name: str
    """The figure's name comes from it."""
    draw: Callable[[], bytes]


@dataclass(frozen=True)
class DevExercise:
    label: str
    max_points: str
    task: str
    sample_solution: str
    rubric: dict[str, Any]
    title: str | None = None
    confirmed: bool = True
    """False: the rubric stays a draft (unfinished rubrics show their problems)."""
    figures: tuple[DevFigure, ...] = ()


def add_exercises(
    session: Session, data_dir: DataDir, form_id: int, specs: list[DevExercise]
) -> list[Exercise]:
    added: list[Exercise] = []
    for spec in specs:
        exercise: Exercise = exercises.create_exercise(
            session,
            form_id,
            label=spec.label,
            title=spec.title,
            task=spec.task,
            max_points=Decimal(spec.max_points),
            point_step=None,  # the exam's: 0.5
            sample_solution=spec.sample_solution,
        )
        rubric: Rubric = Rubric.model_validate(obj=spec.rubric)
        exercises.save_rubric_draft(session, exercise.id, rubric=rubric)
        if spec.confirmed:
            exercises.confirm_rubric(session, exercise.id)
        for figure in spec.figures:
            figures.add_figure(
                session,
                data_dir,
                exercise.id,
                data=figure.draw(),
                file_name=figure.file_name,
                origin="upload",
            )
        added.append(exercise)
    return added


TEST_1: list[DevExercise] = [
    DevExercise(
        label="1",
        title="Variablen und Ausgabe",
        max_points="4",
        task=(
            "Deklariere eine Variable `alter` mit dem passenden Datentyp und weise ihr den "
            "Wert 17 zu. Gib danach mit `System.out.println` den Satz `Ich bin 17 Jahre alt.` "
            "aus. Die Zahl soll dabei aus der Variable kommen."
        ),
        sample_solution=(
            '```java\nint alter = 17;\nSystem.out.println("Ich bin " + alter + " Jahre alt.");\n```'
        ),
        rubric={
            "criteria": [
                {
                    "id": "deklaration",
                    "description": "Variable `alter` als `int` deklariert und mit 17 initialisiert",
                    "max_points": 2,
                    "levels": [
                        {"points": 2, "when": "`int` und Wert 17"},
                        {"points": 1, "when": "Anderer Zahltyp (z. B. `double`) oder Wert fehlt"},
                    ],
                },
                {
                    "id": "ausgabe",
                    "description": "Satz mit Verkettung ausgegeben, Zahl aus der Variable",
                    "max_points": 2,
                },
            ],
            "accepted_alternatives": [
                '`System.out.printf("Ich bin %d Jahre alt.%n", alter);` ist gleichwertig.'
            ],
            "common_mistakes": [
                {
                    "description": "Zahl direkt in den Text geschrieben statt aus der Variable",
                    "criterion": "ausgabe",
                    "deduction": 1,
                },
                {
                    "description": "Leerzeichen vor oder nach der Zahl fehlen",
                    "criterion": "ausgabe",
                    "deduction": 0.5,
                },
            ],
            "follow_on_errors": FOLLOW_ON,
        },
    ),
    DevExercise(
        label="2",
        title="Methode mit Bedingung",
        max_points="5",
        task=(
            "Schreibe die Methode `istVolljaehrig(int alter)` fertig: Sie gibt `true` zurück, "
            "wenn `alter` mindestens 18 ist, und sonst `false`.\n\n"
            "```java\npublic static boolean istVolljaehrig(int alter) {\n"
            "    // dein Code\n}\n```"
        ),
        sample_solution=(
            "```java\npublic static boolean istVolljaehrig(int alter) {\n"
            "    return alter >= 18;\n}\n```"
        ),
        rubric={
            "criteria": [
                {
                    "id": "kopf",
                    "description": "Methodenkopf: Rückgabetyp `boolean`, Parameter `int alter`",
                    "max_points": 1,
                },
                {
                    "id": "bedingung",
                    "description": "Bedingung prüft «mindestens 18»",
                    "max_points": 2,
                    "levels": [
                        {"points": 2, "when": "`alter >= 18` oder gleichwertig (`alter > 17`)"},
                        {"points": 1, "when": "Grenze falsch, z. B. `alter > 18`"},
                    ],
                },
                {
                    "id": "rueckgabe",
                    "description": "Gibt in allen Fällen den richtigen Wert zurück",
                    "max_points": 2,
                },
            ],
            "accepted_alternatives": [
                "`if (alter >= 18) { return true; } else { return false; }` ist gleichwertig."
            ],
            "common_mistakes": [
                {
                    "description": "`=>` statt `>=` geschrieben",
                    "criterion": "bedingung",
                    "deduction": 0.5,
                }
            ],
            "follow_on_errors": FOLLOW_ON,
        },
    ),
    DevExercise(
        label="3",
        max_points="6",
        task=(  # no title: lists show the start of the task
            "Berechne mit einer Schleife die Summe $\\sum_{i=1}^{100} i$ und gib sie aus. "
            "Verwende diese Variablen:\n\n"
            "| Variable | Bedeutung |\n| --- | --- |\n"
            "| `i` | Zähler der Schleife |\n| `summe` | Summe bis jetzt |"
        ),
        sample_solution=(
            "```java\nint summe = 0;\nfor (int i = 1; i <= 100; i++) {\n    summe += i;\n}\n"
            "System.out.println(summe); // 5050\n```"
        ),
        rubric={
            "criteria": [
                {
                    "id": "schleife",
                    "description": "Schleife läuft genau von 1 bis 100",
                    "max_points": 3,
                    "levels": [
                        {"points": 3, "when": "Grenzen korrekt"},
                        {"points": 1.5, "when": "Eine Grenze um eins falsch, z. B. `i < 100`"},
                    ],
                },
                {
                    "id": "summe",
                    "description": "Summe mit 0 initialisiert und korrekt aufaddiert",
                    "max_points": 2,
                },
                {"id": "ausgabe", "description": "Ergebnis ausgegeben", "max_points": 1},
            ],
            "accepted_alternatives": ["Eine `while`-Schleife ist gleichwertig."],
            "follow_on_errors": FOLLOW_ON,
            "notes": (
                "Die Formel n * (n + 1) / 2 allein erfüllt die Aufgabe nicht: "
                "verlangt ist eine Schleife."
            ),
        },
    ),
]
"""15 points; every rubric confirmed."""

TEST_2: list[DevExercise] = [
    DevExercise(
        label="1",
        max_points="4",
        task="Gib mit einer Schleife alle geraden Zahlen von 2 bis 20 aus.",
        sample_solution=(
            "```java\nfor (int i = 2; i <= 20; i += 2) {\n    System.out.println(i);\n}\n```"
        ),
        rubric={
            "criteria": [
                {"id": "schleife", "description": "Schleife von 2 bis 20", "max_points": 2},
                {
                    "id": "gerade",
                    "description": "Nur gerade Zahlen (Schritt 2 oder `% 2 == 0`)",
                    "max_points": 1,
                },
                {"id": "ausgabe", "description": "Jede Zahl ausgegeben", "max_points": 1},
            ],
            "follow_on_errors": FOLLOW_ON,
        },
    ),
    DevExercise(
        label="2a",
        max_points="3",
        task=(
            "Erstelle ein `int`-Array `werte` mit den Werten 3, 7 und 12, wie es die Abbildung "
            "zeigt:\n\n![Das Array werte mit den Indexen 0 bis 2](figure:array-werte)"
        ),
        sample_solution="```java\nint[] werte = {3, 7, 12};\n```",
        figures=(DevFigure(file_name="Array werte.png", draw=dev_figures.array_werte),),
        rubric={  # unfinished: 2 of 3 points distributed
            "criteria": [
                {"id": "typ", "description": "Typ `int[]`", "max_points": 1},
                {
                    "id": "werte",
                    "description": "Die drei Werte in der richtigen Reihenfolge",
                    "max_points": 1,
                },
            ],
            "follow_on_errors": FOLLOW_ON,
        },
        confirmed=False,
    ),
    DevExercise(
        label="2b",
        max_points="3",
        task="Berechne den Durchschnitt der Werte im Array aus Aufgabe 2a und gib ihn aus.",
        sample_solution=(
            "```java\nint summe = 0;\nfor (int wert : werte) {\n    summe += wert;\n}\n"
            "System.out.println((double) summe / werte.length);\n```"
        ),
        rubric={"follow_on_errors": FOLLOW_ON},  # not started: no criteria yet
        confirmed=False,
        figures=(DevFigure(file_name="Durchschnitt.png", draw=dev_figures.bar_chart),),  # unplaced
    ),
    DevExercise(
        label="3",
        title="Datentypen",
        max_points="2",
        task=(  # multiple choice: checkboxes, ticked in the sample solution
            "Welche Aussagen stimmen? Kreuze alle richtigen an.\n\n"
            "- [ ] `int` speichert Kommazahlen.\n"
            "- [ ] Ein `String` steht in einfachen Anführungszeichen.\n"
            "- [ ] `boolean` kennt nur `true` und `false`.\n"
            "- [ ] Ein Array hat eine feste Länge."
        ),
        sample_solution=(
            "- [ ] `int` speichert Kommazahlen.\n"
            "- [ ] Ein `String` steht in einfachen Anführungszeichen.\n"
            "- [x] `boolean` kennt nur `true` und `false`.\n"
            "- [x] Ein Array hat eine feste Länge."
        ),
        rubric={
            "criteria": [
                {
                    "id": "aussagen",
                    "description": "Jede Aussage richtig angekreuzt oder richtig leer gelassen",
                    "max_points": 2,
                    "levels": [
                        {"points": 2, "when": "Alle vier richtig"},
                        {"points": 1, "when": "Drei richtig"},
                    ],
                },
            ],
        },
    ),
]
"""12 points; two rubrics still drafts, so the exam isn't ready for grading."""

VARIANT_B_TASK_1: str = TEST_1[0].task.replace("17", "16")
VARIANT_B_SOLUTION_1: str = TEST_1[0].sample_solution.replace("17", "16")
