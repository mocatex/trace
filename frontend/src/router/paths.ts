/** The addresses of the detail pages, in one place (the routes are in index.ts). */
export const paths = {
    class: (id: number): string => `/classes/${String(id)}`,
    module: (id: number): string => `/modules/${String(id)}`,
    course: (id: number): string => `/courses/${String(id)}`,
    exam: (id: number): string => `/exams/${String(id)}`,
    exercise: (id: number): string => `/exercises/${String(id)}`,
};
