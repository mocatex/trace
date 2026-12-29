import type { Exam } from "@/api/exams";

/** The steps of an exam (spec §5), each its own page under /exams/<id>/<step>. */
export type StepKey =
    | "exercises"
    | "scans"
    | "regions"
    | "students"
    | "grading"
    | "review"
    | "reports"
    | "contested"
    | "evaluation";

export interface Step {
    key: StepKey;
    icon: string;
}

export const STEPS: readonly Step[] = [
    { key: "exercises", icon: "i-lucide-list-checks" },
    { key: "scans", icon: "i-lucide-scan-line" },
    { key: "regions", icon: "i-lucide-crop" },
    { key: "students", icon: "i-lucide-user-check" },
    { key: "grading", icon: "i-lucide-sparkles" },
    { key: "review", icon: "i-lucide-eye" },
    { key: "reports", icon: "i-lucide-file-text" },
    { key: "contested", icon: "i-lucide-message-square-warning" },
    { key: "evaluation", icon: "i-lucide-chart-column" },
];

/** What the steps need to know about an exam. */
export type StepsOf = Pick<Exam, "status" | "progress" | "is_evaluation" | "review_done">;

/** An exam's own steps: an evaluation exam (a past exam, to measure the AI) has Evaluation
 * instead of Review, Reports and Contested; every other exam has no Evaluation. */
export function stepsOf(exam: Pick<Exam, "is_evaluation">): readonly Step[] {
    const left: ReadonlySet<StepKey> = new Set(
        exam.is_evaluation ? ["review", "reports", "contested"] : ["evaluation"],
    );
    return STEPS.filter((step) => !left.has(step.key));
}

/** The steps between "Start scans" and grading, all while the exam is in "ingest". */
const INGEST_STEPS: readonly StepKey[] = ["scans", "regions", "students"];

/** A step of the scans phase is done once its work is: then the next one can start. Each can
 * be undone (e.g. every upload deleted), and none of them locks anything. */
function ingestStepDone(step: StepKey, progress: Exam["progress"]): boolean {
    switch (step) {
        case "scans":
            // Once reports are out, it's about a late exam's copies.
            return progress.copies > progress.copies_released && progress.uploads_not_ready === 0;
        case "regions":
            return progress.exercises_without_region === 0 && progress.forms_without_name_box === 0;
        case "students":
            // Every copy has its student and variant, and every student of the class has a
            // copy or is marked absent.
            return (
                progress.copies > 0 &&
                progress.copies_without_student === 0 &&
                progress.copies_without_variant === 0 &&
                progress.students_missing === 0
            );
        default:
            return false;
    }
}

/** Where the work on an exam continues, and where it opens. While the scans come in, that's the
 * first of Scans, Regions and Students not done yet; once all three are, Grading (its
 * confirmation comes first), so Students gets its tick. The review is done once everything in it
 * is checked: then it's the reports' turn, until all are ticked as sent, and then that of what
 * students contest, where the exam is finished too. */
export function currentStep(exam: StepsOf): StepKey {
    switch (exam.status) {
        case "setup":
            return "exercises";
        case "ingest":
            return INGEST_STEPS.find((step) => !ingestStepDone(step, exam.progress)) ?? "grading";
        case "grading":
            return "grading";
        case "review":
            if (exam.is_evaluation) {
                return "evaluation";
            }
            return exam.review_done ? "reports" : "review";
        case "released":
        case "final":
            if (exam.is_evaluation) {
                return "evaluation";
            }
            if (exam.status === "final") {
                return "contested"; // its overview of the final results
            }
            return exam.progress.reports_to_send > 0 ? "reports" : "contested";
    }
}

export type StepState = "done" | "current" | "later";

/** Steps before the current one are done; a final exam has every step done. While the scans
 * come in, each of their steps is done as its own work is, so a step after the current one can
 * be done too (e.g. regions drawn, then every upload deleted). */
export function stepState(step: StepKey, exam: StepsOf): StepState {
    if (exam.status === "final") {
        return "done";
    }
    const current: StepKey = currentStep(exam);
    if (step === current) {
        return "current";
    }
    if (exam.status === "ingest" && INGEST_STEPS.includes(step)) {
        return ingestStepDone(step, exam.progress) ? "done" : "later";
    }
    const steps: readonly Step[] = stepsOf(exam);
    const at: number = steps.findIndex((s) => s.key === current);
    return steps.findIndex((s) => s.key === step) < at ? "done" : "later";
}
