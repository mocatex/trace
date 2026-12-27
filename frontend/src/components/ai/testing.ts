/** What /api/settings/ai answers, for the tests of the parts that show it. */
import type { Ai } from "@/api/ai";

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
        grading: { model: "claude-opus-5-6", effort: "high" },
        preparing: { model: "claude-sonnet-5-6", effort: "high" },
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
        ...changes,
    };
}

/** Claude Code with only the token from .env: its built-in models, no date entered. */
export function tokenAi(changes: Partial<Ai> = {}): Ai {
    return claudeCodeAi({
        credentials: "token",
        expires_at: null,
        grading: { model: "claude-opus-5-5", effort: "high" },
        preparing: { model: "claude-sonnet-5-5", effort: "high" },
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
        ...changes,
    };
}
