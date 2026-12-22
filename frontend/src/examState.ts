import type { BadgeProps } from "@nuxt/ui";

import type { Exam, ExamStatus, ExamSummary, ExerciseSummary } from "@/api/exams";

type Color = NonNullable<BadgeProps["color"]>;

/** The badge color of each exam state: grey while it's prepared, blue while the scans come
 * in and the AI grades, amber while the teacher reviews, green once the students have it. */
export const STATUS_COLOR: Record<ExamStatus, Color> = {
    setup: "neutral",
    ingest: "info",
    grading: "info",
    review: "warning",
    released: "success",
    final: "success",
};

/** The exam's total; with variants, the first one's (they must be equal before the scans). */
export function examTotal(exam: Pick<Exam, "forms">): number {
    return exam.forms[0]?.total ?? 0;
}

/** The finest step a student's total can move in, so the mark table counts in it;
 * `fallback` while the exam has no exercises. */
export function finestPointStep(exam: Pick<Exam, "forms">, fallback: number): number {
    const steps: number[] = exam.forms.flatMap((f) => f.exercises.map((e) => e.point_step));
    return steps.length > 0 ? Math.min(...steps) : fallback;
}

/** Something a setup exam still needs before the scans can come in. */
export interface Issue {
    /** i18n key; plural keys get `n`. */
    key: string;
    n: number;
    icon: string;
}

/** What keeps an exam in setup from being ready for the scans, most basic first; empty when
 * it's ready (or past setup). */
export function readinessIssues(
    exam: Pick<ExamSummary, "status" | "exercise_count" | "open_rubrics" | "totals_differ">,
): Issue[] {
    if (exam.status !== "setup") {
        return [];
    }
    if (exam.exercise_count === 0) {
        return [{ key: "exams.issues.noExercises", n: 0, icon: "i-lucide-list-plus" }];
    }
    const issues: Issue[] = [];
    if (exam.open_rubrics > 0) {
        issues.push({
            key: "exams.issues.openRubrics",
            n: exam.open_rubrics,
            icon: "i-lucide-list-checks",
        });
    }
    if (exam.totals_differ) {
        issues.push({ key: "exams.issues.totalsDiffer", n: 0, icon: "i-lucide-scale" });
    }
    return issues;
}

/** An exercise's rubric in one badge. */
export function rubricBadge(exercise: Pick<ExerciseSummary, "rubric_ready" | "has_draft">): {
    key: string;
    color: Color;
} {
    if (!exercise.rubric_ready) {
        return { key: "exams.rubric.open", color: "warning" };
    }
    return exercise.has_draft
        ? { key: "exams.rubric.confirmedWithDraft", color: "success" }
        : { key: "exams.rubric.confirmed", color: "success" };
}
