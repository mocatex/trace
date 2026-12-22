import { api } from "./client";
import { send, sendVoid } from "./errors";
import type { components } from "./schema";

export type Student = components["schemas"]["StudentOut"];
export type StudentInput = components["schemas"]["StudentIn"];
export type StudentImport = components["schemas"]["StudentImportOut"];
export type ImportProblem = components["schemas"]["ListProblemOut"];

/** Refused (`student_exists`) if the class has a student with this name already. */
export function addStudent(classId: number, student: StudentInput): Promise<Student> {
    return send(
        api.POST("/api/classes/{class_id}/students", {
            params: { path: { class_id: classId } },
            body: student,
        }),
    );
}

export function editStudent(id: number, student: StudentInput): Promise<Student> {
    return send(
        api.PUT("/api/students/{student_id}", {
            params: { path: { student_id: id } },
            body: student,
        }),
    );
}

/**
 * Read a pasted list ("Lastname, Firstname" per line, or columns copied from Excel).
 * With `dryRun` nothing is saved: the answer is the preview (students to add, skipped
 * lines with their reason). Without, the students are added and `created` counts them.
 */
export function importStudents(
    classId: number,
    text: string,
    dryRun: boolean,
): Promise<StudentImport> {
    return send(
        api.POST("/api/classes/{class_id}/students/import", {
            params: { path: { class_id: classId } },
            body: { text, dry_run: dryRun },
        }),
    );
}

/** Mark students as left: they stay in the class, greyed out, with all their marks. */
export function leaveClass(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/students/leave", { body: { ids } }));
}

export function rejoinClass(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/students/rejoin", { body: { ids } }));
}

/** All or none: refused (`student_has_exam_data`) if any of them has exam data (from M3 on). */
export function removeStudents(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/students/remove", { body: { ids } }));
}
