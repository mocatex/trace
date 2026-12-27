/** What /api/settings/ai answers, for the tests of the parts that show it. */
import type { Ai, ModelOption, Models } from "@/api/ai";

/** Claude Code with a stored login, its models picked from the account, after one call. */
export function claudeCodeAi(changes: Partial<Ai> = {}): Ai {
    return {
        provider: "claude_code",
        available: true,
        version: "2.1.346",
        expected_version: "2.1.346",
        credentials: "login",
        expires_at: "2027-01-15T03:07:08Z",
        can_log_in: true,
        login: null,
        grading: { model: "claude-opus-5-6", effort: "high", by_teacher: false },
        preparing: { model: "claude-sonnet-5-6", effort: "high", by_teacher: false },
        models_from: "account",
        report: {
            checked_at: new Date(2026, 11, 27, 14, 2).toISOString(), // 14:02 local time
            problem: null,
            credential_expires_at: "2027-01-15T03:07:08Z",
            five_hour: { used: 0.37, resets_at: null },
            seven_day: { used: 0.15, resets_at: null },
            using_extra_usage: false,
        },
        issue: null,
        claude_code: { allow_extra_usage: false, token_created_on: null, token_expires_at: null },
        fake: null,
        can_self_test: true,
        last_self_test: null,
        ...changes,
    };
}

/** Claude Code with only the token from .env: its built-in models, no date entered. */
export function tokenAi(changes: Partial<Ai> = {}): Ai {
    return claudeCodeAi({
        credentials: "token",
        expires_at: null,
        grading: { model: "claude-opus-5-5", effort: "high", by_teacher: false },
        preparing: { model: "claude-sonnet-5-5", effort: "high", by_teacher: false },
        models_from: "built_in",
        report: null,
        ...changes,
    });
}

export function fakeAi(changes: Partial<Ai> = {}): Ai {
    return {
        ...claudeCodeAi(),
        provider: "fake",
        version: null,
        expected_version: null,
        credentials: "not_needed",
        expires_at: null,
        can_log_in: false,
        grading: null,
        preparing: null,
        models_from: null,
        report: null,
        claude_code: null,
        fake: { delay_seconds: 1, flag_percent: 10, invalid_percent: 5, usage_limit_until: null },
        can_self_test: false,
        ...changes,
    };
}

const LEVELS: string[] = ["low", "medium", "high", "xhigh", "max"];

function model(id: string, label: string, changes: Partial<ModelOption> = {}): ModelOption {
    return { id, label, description: "", efforts: LEVELS, older: false, ...changes };
}

/** What Claude Code lists with the login: current models, then a few older ones. */
export function accountModels(changes: Partial<Models> = {}): Models {
    return {
        models: [
            model("claude-opus-5-6", "Opus 5.6"),
            model("claude-opus-5-5", "Opus 5.5"),
            model("claude-sonnet-5-6", "Sonnet 5.6"),
            model("claude-haiku-5-5", "Haiku 5.5"),
            model("claude-haiku-4-5-20251001", "Haiku 4.5", { efforts: [], older: true }),
            model("claude-opus-4-6", "Opus 4.6", {
                efforts: ["low", "medium", "high", "max"],
                older: true,
            }),
        ],
        source: "account",
        newer: {},
        ...changes,
    };
}

/** What Claude Code lists with only the token: its built-in models. */
export function builtInModels(): Models {
    return {
        models: [model("claude-opus-5-5", "Opus 5.5"), model("claude-sonnet-5-5", "Sonnet 5.5")],
        source: "built_in",
        newer: {},
    };
}

export { model as modelOption };
