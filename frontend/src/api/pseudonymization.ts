import { api } from "./client";
import { send } from "./errors";
import type { Exam } from "./exams";
import type { components } from "./schema";

/** A copy whose answers don't all reach the AI as drawn: only a warning before grading. */
export type CutProblems = components["schemas"]["CutProblemsOut"];
/** One answer exactly as the AI would get it, with the copy it's from. */
export type Sample = components["schemas"]["SampleOut"];

export function fetchCutProblems(examId: number): Promise<CutProblems[]> {
    return send(
        api.GET("/api/exams/{exam_id}/cut-problems", { params: { path: { exam_id: examId } } }),
    );
}

/** One random answer per exercise of every variant with copies; the same for the same seed. */
export function fetchSamples(examId: number, seed: number): Promise<Sample[]> {
    return send(
        api.GET("/api/exams/{exam_id}/samples", {
            params: { path: { exam_id: examId }, query: { seed } },
        }),
    );
}

/** ingest → grading once everything is ready (`not_ready` otherwise): from then on the AI may
 * get the answers, by their pseudonyms only; scans, regions, students and exercises lock. */
export function confirmPseudonymization(examId: number): Promise<Exam> {
    return send(
        api.POST("/api/exams/{exam_id}/confirm-pseudonymization", {
            params: { path: { exam_id: examId } },
        }),
    );
}

/** ingest → released: the late exam doesn't take place after all. 409 `late_scans_there`. */
export function backToReleased(examId: number): Promise<Exam> {
    return send(
        api.POST("/api/exams/{exam_id}/back-to-released", {
            params: { path: { exam_id: examId } },
        }),
    );
}

/** grading, review or released → ingest, for a late scan; grading then needs a new confirmation. */
export function backToScans(examId: number): Promise<Exam> {
    return send(
        api.POST("/api/exams/{exam_id}/back-to-scans", { params: { path: { exam_id: examId } } }),
    );
}
