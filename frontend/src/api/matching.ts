import { api } from "./client";
import { send, sendVoid } from "./errors";
import type { components } from "./schema";

/** The Students step: every copy with its student and variant, and the exam's class. */
export type Matching = components["schemas"]["MatchingOut"];
export type CopyMatch = components["schemas"]["CopyMatchOut"];
export type StudentMatch = components["schemas"]["StudentMatchOut"];
export type MatchInput = components["schemas"]["MatchIn"];
/** A student taken from one copy for another: that copy is without a student now. */
export type Moved = components["schemas"]["MovedOut"];
/** What a copy set aside was, to bring it back. */
export type SetAside = components["schemas"]["SetAsideOut"];
/** The name reader at work: it reads the names on this computer, never the AI. */
export type ReaderStatus = components["schemas"]["ReaderOut"];
export type ReaderState = ReaderStatus["state"];

export function fetchMatching(examId: number): Promise<Matching> {
    return send(
        api.GET("/api/exams/{exam_id}/matching", { params: { path: { exam_id: examId } } }),
    );
}

/** Reads the names not read yet, in the background (nothing while it reads, or after a
 * failed attempt unless `retry`). */
export function readNames(examId: number, retry = false): Promise<ReaderStatus> {
    return send(
        api.POST("/api/exams/{exam_id}/name-reader", {
            params: { path: { exam_id: examId } },
            body: { retry },
        }),
    );
}

/** Each copy gets its student, in order; a student who has another copy moves here. */
export async function matchCopies(examId: number, matches: MatchInput[]): Promise<Moved[]> {
    const done = await send(
        api.PUT("/api/exams/{exam_id}/matches", {
            params: { path: { exam_id: examId } },
            body: { matches },
        }),
    );
    return done.moved;
}

export function setAbsent(examId: number, studentId: number, absent: boolean): Promise<void> {
    return sendVoid(
        api.PUT("/api/exams/{exam_id}/absences/{student_id}", {
            params: { path: { exam_id: examId, student_id: studentId } },
            body: { absent },
        }),
    );
}

/** 409 `copy_has_own_regions` unless `dropRegions`: they belong to the old variant; 409
 * `copies_graded` unless `deleteGrades`: a graded copy loses its grades. */
export function setVariant(
    copyId: number,
    formId: number,
    dropRegions = false,
    deleteGrades = false,
): Promise<void> {
    return sendVoid(
        api.PUT("/api/copies/{copy_id}/variant", {
            params: { path: { copy_id: copyId } },
            body: { form_id: formId, drop_regions: dropRegions, delete_grades: deleteGrades },
        }),
    );
}

/** Not a student's copy: its pages are set aside, as in the page strip. 409 `copies_graded`
 * unless `deleteGrades`. */
export function setCopyAside(copyId: number, deleteGrades = false): Promise<SetAside> {
    return send(
        api.POST("/api/copies/{copy_id}/set-aside", {
            params: { path: { copy_id: copyId }, query: { delete_grades: deleteGrades } },
        }),
    );
}

/** Undo of `setCopyAside`: the pages become one copy again. */
export async function bringBackCopy(examId: number, gone: SetAside): Promise<number> {
    const copy = await send(
        api.POST("/api/exams/{exam_id}/copies", {
            params: { path: { exam_id: examId } },
            body: gone,
        }),
    );
    return copy.id;
}
