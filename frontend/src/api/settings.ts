import { api } from "./client";
import { send } from "./errors";
import type { ExamSettings } from "./exams";
import type { components } from "./schema";

/** The fake grader's settings (only while TRACE runs with it): Settings → Fake grader. */
export type FakeGrader = components["schemas"]["FakeGraderOut"];
export type FakeGraderInput = components["schemas"]["FakeGraderIn"];

/** What every new exam starts with (Settings → Defaults for new exams). */
export function fetchExamDefaults(): Promise<ExamSettings> {
    return send(api.GET("/api/settings/exam-defaults"));
}

/** Only new exams use them; existing exams keep their settings. */
export function saveExamDefaults(defaults: ExamSettings): Promise<ExamSettings> {
    return send(api.PUT("/api/settings/exam-defaults", { body: defaults }));
}

/** 409 `fake_grader_off` unless TRACE runs with the fake grader. */
export function fetchFakeGrader(): Promise<FakeGrader> {
    return send(api.GET("/api/settings/fake-grader"));
}

/** Takes effect at the next answer, also in a running run. */
export function saveFakeGrader(input: FakeGraderInput): Promise<FakeGrader> {
    return send(api.PUT("/api/settings/fake-grader", { body: input }));
}

/** For a minute every call hits the usage limit: a running run pauses, then goes on. */
export function hitUsageLimit(): Promise<FakeGrader> {
    return send(api.POST("/api/settings/fake-grader/usage-limit"));
}

/** Claude Code's state (Settings → Claude Code); only in TRACE's Docker container. */
export type ClaudeCode = components["schemas"]["ClaudeCodeOut"];
export type ClaudeCodeIssue = components["schemas"]["ClaudeCodeIssue"];
/** One of the subscription's usage windows, as the last call reported it. */
export type UsageWindow = components["schemas"]["UsageWindow"];

export function fetchClaudeCode(): Promise<ClaudeCode> {
    return send(api.GET("/api/settings/claude-code"));
}

/** One tiny call with the grading model (a few seconds). 409 `not_in_container` natively. */
export function checkClaudeCode(): Promise<ClaudeCode> {
    return send(api.POST("/api/settings/claude-code/check"));
}
