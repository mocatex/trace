import type { BadgeProps } from "@nuxt/ui";

import type { Exam, ExamForm, ExamStatus, ExamSummary, ExerciseSummary } from "@/api/exams";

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

/** The state badge of an exam: its status, except that a graded evaluation exam (review and
 * after, which it has no steps for) shows as "graded", in green. */
export function statusLook(exam: { status: ExamStatus; is_evaluation: boolean }): {
    key: string;
    color: Color;
} {
    if (exam.is_evaluation && ["review", "released", "final"].includes(exam.status)) {
        return { key: "graded", color: "success" };
    }
    return { key: exam.status, color: STATUS_COLOR[exam.status] };
}

/** What the archive rules need of a course (and of an exam's course). */
interface ArchivableCourse {
    school_class: { archived_at: string | null };
    module: { archived_at: string | null };
}

/** Whether the course's class or module is archived: then it and its exams are read-only. */
export function courseArchived(course: ArchivableCourse): boolean {
    return course.school_class.archived_at !== null || course.module.archived_at !== null;
}

type ArchivableExam = { archived_at: string | null; course: ArchivableCourse };

/** Whether the exam is read-only because it, its class or its module is archived. */
export function examArchived(exam: ArchivableExam): boolean {
    return exam.archived_at !== null || courseArchived(exam.course);
}

type ExamState = ArchivableExam & { status: ExamStatus };

/** Whether the exam's structure can change (its code, variants, the list of exercises): only in
 * setup, since scans and regions refer to it, and not while it, its class or module is archived.
 * The backend checks the same. */
export function structureChangeable(exam: ExamState): boolean {
    return exam.status === "setup" && !examArchived(exam);
}

type FormState = Pick<ExamForm, "in_preparation" | "released">;

/** Whether reports are out: also while the exam is back in an earlier step for a late exam.
 * What the others have then stays as it is; the backend refuses every change to it. */
export function reportsOut(exam: { forms: Pick<ExamForm, "released">[] }): boolean {
    return exam.forms.some((form) => form.released);
}

function beforeGrading(exam: ExamState): boolean {
    return (exam.status === "setup" || exam.status === "ingest") && !examArchived(exam);
}

/** Whether the settings can change: until grading starts or reports are out, and not while it,
 * its class or module is archived. */
export function contentChangeable(exam: ExamState & { forms: FormState[] }): boolean {
    return beforeGrading(exam) && !reportsOut(exam);
}

/** Whether everyone's results are fixed: the reports are out, and no late exam is on its way. */
export function resultsFixed(exam: { status: ExamStatus }): boolean {
    return exam.status === "released" || exam.status === "final";
}

/** Whether an absent student can still write the exam later: the scans have started, and the exam
 * isn't final. */
export function lateExamPossible(exam: ExamState): boolean {
    return ["ingest", "grading", "review", "released"].includes(exam.status) && !examArchived(exam);
}

/** Whether this variant's exercises can be added, removed and sorted, and the variant removed:
 * as the exam's structure, or while it's prepared for a late exam (no scan of it yet). */
export function formStructureChangeable(exam: ExamState, form: FormState): boolean {
    return structureChangeable(exam) || (form.in_preparation && lateExamPossible(exam));
}

/** Whether this variant's texts, points, rubrics and figures can change: until grading starts
 * and while no report on it is out, or while it's prepared for a late exam. */
export function formContentChangeable(exam: ExamState, form: FormState): boolean {
    return (
        (beforeGrading(exam) && !form.released) || (form.in_preparation && lateExamPossible(exam))
    );
}

/** The exam's forms without a variant still prepared for a late exam: nobody wrote it yet. */
export function formsInUse<F extends Pick<ExamForm, "in_preparation">>(exam: { forms: F[] }): F[] {
    return exam.forms.filter((form) => !form.in_preparation);
}

/** What a variant in preparation still needs before its answers can be graded. */
export function preparationIssues(exam: Pick<Exam, "forms">, form: ExamForm): Issue[] {
    const open: number = form.exercises.filter((e) => !e.rubric_ready).length;
    const total: number | undefined = formsInUse(exam)[0]?.total;
    const issues: Issue[] = [];
    if (open > 0) {
        issues.push({
            key: "exams.issues.openRubrics",
            n: open,
            icon: "i-lucide-list-checks",
            before: "grading",
        });
    }
    if (total !== undefined && total !== form.total) {
        issues.push({
            key: "exams.issues.totalsDiffer",
            n: 0,
            icon: "i-lucide-scale",
            before: "grading",
        });
    }
    return issues;
}

/** The exam's total; with variants, the first one's (they must be equal before grading). */
export function examTotal(exam: Pick<Exam, "forms">): number {
    return exam.forms[0]?.total ?? 0;
}

/** The finest step a student's total can move in, so the mark table counts in it;
 * `fallback` while the exam has no exercises. */
export function finestPointStep(exam: Pick<Exam, "forms">, fallback: number): number {
    const steps: number[] = exam.forms.flatMap((f) => f.exercises.map((e) => e.point_step));
    return steps.length > 0 ? Math.min(...steps) : fallback;
}

/** Something an exam still needs: before the scans can start, or before grading can. */
export interface Issue {
    /** i18n key; plural keys get `n`. */
    key: string;
    n: number;
    icon: string;
    before: "scans" | "grading";
}

export type Readiness = Pick<
    ExamSummary,
    "status" | "exercise_count" | "empty_forms" | "open_rubrics" | "totals_differ"
>;

/** What an exam in setup or with its scans coming in still needs, most basic first: exercises
 * in every form before the scans; confirmed rubrics and equal variant totals before grading.
 * Empty when nothing is missing, and once grading has started. */
export function readinessIssues(exam: Readiness): Issue[] {
    if (exam.status !== "setup" && exam.status !== "ingest") {
        return [];
    }
    if (exam.exercise_count === 0) {
        return [
            { key: "exams.issues.noExercises", n: 0, icon: "i-lucide-list-plus", before: "scans" },
        ];
    }
    const issues: Issue[] = [];
    if (exam.empty_forms > 0) {
        issues.push({
            key: "exams.issues.emptyVariants",
            n: exam.empty_forms,
            icon: "i-lucide-list-plus",
            before: "scans",
        });
    }
    if (exam.open_rubrics > 0) {
        issues.push({
            key: "exams.issues.openRubrics",
            n: exam.open_rubrics,
            icon: "i-lucide-list-checks",
            before: "grading",
        });
    }
    if (exam.totals_differ) {
        issues.push({
            key: "exams.issues.totalsDiffer",
            n: 0,
            icon: "i-lucide-scale",
            before: "grading",
        });
    }
    return issues;
}

/** Whether the scans can start: in setup, every form has an exercise. */
export function readyForScans(exam: Readiness): boolean {
    return exam.status === "setup" && !readinessIssues(exam).some((i) => i.before === "scans");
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
