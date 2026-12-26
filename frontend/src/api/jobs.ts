import { api } from "./client";
import { send } from "./errors";
import type { components } from "./schema";

export type Job = components["schemas"]["JobOut"];
export type JobStatus = Job["status"];

/** A finished job never changes again: no more polling. */
export const FINISHED: readonly JobStatus[] = ["done", "failed", "cancelled"];

export function fetchJob(id: number): Promise<Job> {
    return send(api.GET("/api/jobs/{job_id}", { params: { path: { job_id: id } } }));
}

/** Jobs not finished yet, newest first; of one exam, or all. */
export function fetchActiveJobs(examId?: number): Promise<Job[]> {
    return send(
        api.GET("/api/jobs", { params: { query: { active: true, exam_id: examId ?? null } } }),
    );
}

/** Running: finishes the current step, then pauses. */
export function pauseJob(id: number): Promise<Job> {
    return send(api.POST("/api/jobs/{job_id}/pause", { params: { path: { job_id: id } } }));
}

export function resumeJob(id: number): Promise<Job> {
    return send(api.POST("/api/jobs/{job_id}/resume", { params: { path: { job_id: id } } }));
}

/** Waiting or paused: a new start (null: now) and end (null: runs until it's done). */
export function scheduleJob(
    id: number,
    startAt: string | null,
    endAt: string | null,
): Promise<Job> {
    return send(
        api.POST("/api/jobs/{job_id}/schedule", {
            params: { path: { job_id: id } },
            body: { start_at: startAt, end_at: endAt },
        }),
    );
}

/** Ends it for good; what it has done stays. */
export function cancelJob(id: number): Promise<Job> {
    return send(api.POST("/api/jobs/{job_id}/cancel", { params: { path: { job_id: id } } }));
}

export type DemoJobInput = components["schemas"]["DemoJobIn"];

/** Developer tools only: a job that counts slowly, to try pause and resume. */
export function startDemoJob(input: DemoJobInput): Promise<Job> {
    return send(api.POST("/api/dev/demo-job", { body: input }));
}
