import { api } from "./client";
import { send } from "./errors";
import type { components } from "./schema";

/** The AI provider TRACE grades with (Settings → AI): its connection, the models it uses,
 * what its last call reported, what to fix, and its own options. */
export type Ai = components["schemas"]["AiOut"];
export type AiIssue = components["schemas"]["ProviderIssue"];
export type ModelChoice = components["schemas"]["ModelChoice"];
/** What TRACE uses a model for: grading answers, or preparing exercises (import, rubrics). */
export type Task = "grading" | "preparing";
/** A model as the provider lists it, with the effort levels it takes. */
export type ModelOption = components["schemas"]["ModelOption"];
/** What the provider offers: current models first, then the older ones. */
export type Models = Omit<components["schemas"]["ModelsOut"], "newer"> & {
    /** Per task, a newer model of the kind chosen (Opus 5.7 for Opus 5.6). */
    newer: Partial<Record<Task, ModelOption>>;
};
/** One of the subscription's usage windows, as the last call reported it. */
export type UsageWindow = components["schemas"]["UsageWindow"];
export type ClaudeCodeInput = components["schemas"]["ClaudeCodeIn"];
/** The fake grader's options (only while TRACE runs with it). */
export type FakeGrader = components["schemas"]["FakeGraderOut"];
export type FakeGraderInput = components["schemas"]["FakeGraderIn"];

export function fetchAi(): Promise<Ai> {
    return send(api.GET("/api/settings/ai"));
}

/** Asks the provider (a few seconds the first time). 409 `models_unavailable` with its words. */
export function fetchModels(): Promise<Models> {
    return send(api.GET("/api/settings/ai/models"));
}

/** The teacher's model and effort for `task`; TRACE keeps it until they change it. 409
 * `model_not_offered`, `effort_not_offered`, `models_unavailable`. */
export function chooseModel(task: Task, model: string, effort: string | null): Promise<Ai> {
    return send(
        api.PUT("/api/settings/ai/models/{task}", {
            params: { path: { task } },
            body: { model, effort },
        }),
    );
}

/** One tiny call with the grading model (a few seconds); picks the models on first use. */
export function checkAi(): Promise<Ai> {
    return send(api.POST("/api/settings/ai/check"));
}

/** Starts logging in from this page: `login.url` is the link to open. 409 `no_login` if the
 * provider has no login here. */
export function startLogin(): Promise<Ai> {
    return send(api.POST("/api/settings/ai/login"));
}

/** The code the login page showed. 409 `login_failed` (the message says why): start again. */
export function finishLogin(code: string): Promise<Ai> {
    return send(api.POST("/api/settings/ai/login/code", { body: { code } }));
}

export function cancelLogin(): Promise<Ai> {
    return send(api.DELETE("/api/settings/ai/login"));
}

/** Claude Code forgets the login; a token in .env is used again. */
export function logout(): Promise<Ai> {
    return send(api.POST("/api/settings/ai/logout"));
}

/** All of Claude Code's options at once. 409 `not_claude_code` with another provider. */
export function saveClaudeCode(input: ClaudeCodeInput): Promise<Ai> {
    return send(api.PUT("/api/settings/ai/claude-code", { body: input }));
}

/** Takes effect at the next answer, also in a running run. 409 `fake_grader_off`. */
export function saveFakeGrader(input: FakeGraderInput): Promise<Ai> {
    return send(api.PUT("/api/settings/ai/fake", { body: input }));
}

/** For a minute every call hits the usage limit: a running run pauses, then goes on. */
export function hitUsageLimit(): Promise<Ai> {
    return send(api.POST("/api/settings/ai/fake/usage-limit"));
}

/** The self-test (Settings → AI): its checks with what each found, and for a failed one who
 *  can fix it (`remedy`); a failed test brings a report for GitHub. */
export type SelfTest = components["schemas"]["SelfTestOut"];
export type SelfTestCheck = components["schemas"]["CheckOut"];
/** What fixes a failed check; "update": nothing the teacher can do, TRACE needs an update. */
export type Remedy = NonNullable<SelfTestCheck["remedy"]>;

/** The running or last self-test since TRACE started; null if there was none. */
export function fetchSelfTest(): Promise<SelfTest | null> {
    return send(api.GET("/api/settings/ai/self-test"));
}

/** Starts it in the background (`withGrading`: also three small paid calls). 409
 *  `self_test_running`, `no_self_test`. */
export function startSelfTest(withGrading: boolean): Promise<SelfTest> {
    return send(api.POST("/api/settings/ai/self-test", { body: { with_grading: withGrading } }));
}
