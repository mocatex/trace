import type { ExamStatus } from "@/api/exams";

/** The steps of an exam (spec §5), each its own page under /exams/<id>/<step>. */
export type StepKey =
    | "exercises"
    | "scans"
    | "regions"
    | "students"
    | "grading"
    | "review"
    | "reports";

export interface Step {
    key: StepKey;
    icon: string;
    /** False until the milestone that builds it: its page says it comes later. */
    built: boolean;
}

export const STEPS: readonly Step[] = [
    { key: "exercises", icon: "i-lucide-list-checks", built: true },
    { key: "scans", icon: "i-lucide-scan-line", built: true },
    { key: "regions", icon: "i-lucide-crop", built: false }, // M5
    { key: "students", icon: "i-lucide-user-check", built: false }, // M6
    { key: "grading", icon: "i-lucide-sparkles", built: false }, // M7
    { key: "review", icon: "i-lucide-eye", built: false }, // M11
    { key: "reports", icon: "i-lucide-file-text", built: false }, // M12
];

/** Where the work on an exam continues; an exam opens there. While the scans come in it's the
 * Scans step; from M5 on, Regions and Students follow within the same status. */
export function currentStep(status: ExamStatus): StepKey {
    switch (status) {
        case "setup":
            return "exercises";
        case "ingest":
            return "scans";
        case "grading":
            return "grading";
        case "review":
            return "review";
        case "released":
        case "final":
            return "reports";
    }
}

export type StepState = "done" | "current" | "later";

/** Steps before the current one are done; a final exam has every step done. */
export function stepState(step: StepKey, status: ExamStatus): StepState {
    if (status === "final") {
        return "done";
    }
    const at: number = STEPS.findIndex((s) => s.key === currentStep(status));
    const index: number = STEPS.findIndex((s) => s.key === step);
    if (index < at) {
        return "done";
    }
    return index === at ? "current" : "later";
}
