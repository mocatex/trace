import type { Exam } from "@/api/exams";
import { formsInUse } from "@/examState";
import type { StepKey } from "@/examSteps";

/** One item of the checklist before grading. */
export interface GateCheck {
    /** i18n key under `gate.checks`; plural ones get `n`. */
    key: string;
    n: number;
    ok: boolean;
    /** Where it's fixed. */
    step: StepKey;
}

type GateOf = Pick<Exam, "forms" | "open_rubrics" | "totals_differ" | "progress">;

/** What confirming the pseudonymization needs, in the order of the steps; the backend checks
 * the same (`services/pseudonymization.unmet`). Each item says what's still missing, or that
 * it's done. */
export function gateChecks(exam: GateOf): GateCheck[] {
    const p = exam.progress;
    const variants: boolean = formsInUse(exam).length > 1;
    const list: GateCheck[] = [
        p.copies === 0
            ? { key: "noCopies", n: 0, ok: false, step: "scans" }
            : p.uploads_not_ready > 0
              ? { key: "uploadsNotReady", n: p.uploads_not_ready, ok: false, step: "scans" }
              : p.copies === p.copies_released
                ? { key: "noNewCopies", n: 0, ok: false, step: "scans" }
                : { key: "copies", n: p.copies, ok: true, step: "scans" },
        p.forms_without_name_box > 0
            ? { key: "nameBoxMissing", n: p.forms_without_name_box, ok: false, step: "regions" }
            : { key: "nameBox", n: 0, ok: true, step: "regions" },
        p.exercises_without_region > 0
            ? { key: "regionsMissing", n: p.exercises_without_region, ok: false, step: "regions" }
            : { key: "regions", n: 0, ok: true, step: "regions" },
    ];
    if (variants) {
        list.push(
            p.copies_without_variant > 0
                ? { key: "variantsOpen", n: p.copies_without_variant, ok: false, step: "students" }
                : { key: "variants", n: 0, ok: true, step: "students" },
        );
    }
    list.push(
        p.copies_without_student > 0
            ? { key: "studentsOpen", n: p.copies_without_student, ok: false, step: "students" }
            : { key: "students", n: 0, ok: true, step: "students" },
        p.students_missing > 0
            ? { key: "studentsMissing", n: p.students_missing, ok: false, step: "students" }
            : p.absent > 0
              ? { key: "everyoneWithAbsent", n: p.absent, ok: true, step: "students" }
              : { key: "everyone", n: 0, ok: true, step: "students" },
        exam.open_rubrics > 0
            ? { key: "rubricsOpen", n: exam.open_rubrics, ok: false, step: "exercises" }
            : { key: "rubrics", n: 0, ok: true, step: "exercises" },
    );
    if (variants) {
        list.push(
            exam.totals_differ
                ? { key: "totalsDiffer", n: 0, ok: false, step: "exercises" }
                : { key: "totals", n: 0, ok: true, step: "exercises" },
        );
    }
    return list;
}

/** Whether the pseudonymization can be confirmed. */
export function gateReady(exam: GateOf): boolean {
    return gateChecks(exam).every((check) => check.ok);
}
