import type { StepKey } from "@/examSteps";

/** The addresses of the detail pages, in one place (the routes are in index.ts). */
export const paths = {
    class: (id: number): string => `/classes/${String(id)}`,
    module: (id: number): string => `/modules/${String(id)}`,
    course: (id: number): string => `/courses/${String(id)}`,
    /** Without a step, the exam opens at its current step. */
    exam: (id: number, step?: StepKey): string =>
        step ? `/exams/${String(id)}/${step}` : `/exams/${String(id)}`,
    exercise: (id: number): string => `/exercises/${String(id)}`,
};
