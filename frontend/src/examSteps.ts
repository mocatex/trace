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
    | "evaluation";

export interface Step {
    key: StepKey;
    icon: string;
    /** False until the milestone that builds it: its page says it comes later. */
    built: boolean;
}

export const STEPS: readonly Step[] = [
    { key: "exercises", icon: "i-lucide-list-checks", built: true },
    { key: "scans", icon: "i-lucide-scan-line", built: true },
    { key: "regions", icon: "i-lucide-crop", built: true },
    { key: "students", icon: "i-lucide-user-check", built: true },
    { key: "grading", icon: "i-lucide-sparkles", built: true }, // its confirmation; the run M7
    { key: "review", icon: "i-lucide-eye", built: false }, // M11
    { key: "reports", icon: "i-lucide-file-text", built: false }, // M12
    { key: "evaluation", icon: "i-lucide-chart-column", built: true }, // M9
];

/** What the steps need to know about an exam. */
export type StepsOf = Pick<Exam, "status" | "progress" | "is_evaluation">;

/** An exam's own steps: an evaluation exam (a past exam, to measure the AI) has Evaluation
 * instead of Review and Reports; every other exam has no Evaluation. */
export function stepsOf(exam: Pick<Exam, "is_evaluation">): readonly Step[] {
    const left: ReadonlySet<StepKey> = new Set(
        exam.is_evaluation ? ["review", "reports"] : ["evaluation"],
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
            return progress.copies > 0 && progress.uploads_not_ready === 0;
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

/** Where the work on an exam continues. While the scans come in, that's the first of Scans,
 * Regions and Students not done yet; once all three are, Grading (its confirmation comes
 * first), so Students gets its tick. */
export function currentStep(exam: StepsOf): StepKey {
    switch (exam.status) {
        case "setup":
            return "exercises";
        case "ingest":
            return INGEST_STEPS.find((step) => !ingestStepDone(step, exam.progress)) ?? "grading";
        case "grading":
            return "grading";
        case "review":
            return exam.is_evaluation ? "evaluation" : "review";
        case "released":
        case "final":
            return exam.is_evaluation ? "evaluation" : "reports";
    }
}

/** Where an exam opens: its current step, or, while that isn't built yet, the last built step
 * before it. */
export function openingStep(exam: StepsOf): StepKey {
    const steps: readonly Step[] = stepsOf(exam);
    const at: number = steps.findIndex((s) => s.key === currentStep(exam));
    return steps.slice(0, at + 1).findLast((s) => s.built)?.key ?? "exercises";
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
