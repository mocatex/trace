import { inject, type InjectionKey } from "vue";

import type { Exam } from "@/api/exams";
import type { Resource } from "@/composables/useResource";

/** The exam of the exam pages: loaded once by ExamLayout, shared with the step pages, so a
 * change on one step (e.g. "Start scans") shows in the header and the step bar at once. */
export const EXAM_KEY: InjectionKey<Resource<Exam>> = Symbol("exam");

export function useExamOfPage(): Resource<Exam> {
    const exam: Resource<Exam> | undefined = inject(EXAM_KEY);
    if (!exam) {
        throw new Error("Exam step pages are shown inside ExamLayout");
    }
    return exam;
}
