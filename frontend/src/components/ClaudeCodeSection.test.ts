import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { checkClaudeCode, fetchClaudeCode, type ClaudeCode } from "@/api/settings";
import { i18n } from "@/i18n";

import ClaudeCodeSection from "./ClaudeCodeSection.vue";

vi.mock("@/api/settings");

const CHECKED_AT = new Date(2026, 11, 27, 14, 2).toISOString(); // 14:02 local time

const REPORT: NonNullable<ClaudeCode["report"]> = {
    checked_at: CHECKED_AT,
    problem: null,
    credential_expires_at: "2027-01-15T03:07:08Z",
    five_hour: { used: 0.37, resets_at: null },
    seven_day: { used: 0.15, resets_at: null },
    using_extra_usage: false,
};

const WORKING: ClaudeCode = {
    in_container: true,
    in_use: true,
    version: "2.1.346",
    expected_version: "2.1.346",
    logged_in: true,
    auth_method: "claude.ai",
    grading: { model: "claude-opus-5-6", effort: "high" },
    preparing: { model: "claude-sonnet-5-6", effort: "high" },
    models_from: "account",
    report: REPORT,
    issue: { kind: "expires_soon", severity: "warning", expires_at: "2027-01-15T03:07:08Z" },
};

let wrapper: VueWrapper | undefined;

async function mountSection(answer: ClaudeCode): Promise<VueWrapper> {
    vi.mocked(fetchClaudeCode).mockResolvedValue(answer);
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/:any(.*)*", component: { render: () => null } }],
    });
    wrapper = mount(ClaudeCodeSection, { global: { plugins: [i18n, ui, router] } });
    await flushPromises();
    return wrapper;
}

afterEach(() => {
    wrapper?.unmount();
    vi.resetAllMocks();
});

describe("ClaudeCodeSection", () => {
    it("natively says where Claude Code runs", async () => {
        const section = await mountSection({
            ...WORKING,
            in_container: false,
            in_use: false,
            report: null,
            issue: null,
        });
        expect(section.find("[data-native]").exists()).toBe(true);
        expect(section.find("[data-check-claude]").exists()).toBe(false);
    });

    it("shows the login, the models and the usage windows", async () => {
        const section = await mountSection(WORKING);
        expect(section.get("[data-claude-alert]").text()).toContain(
            "Claude Code's login expires on 15.01.2027",
        );
        expect(section.get("[data-grading-model]").text()).toBe("claude-opus-5-6 · effort high");
        expect(section.get("[data-last-call]").text()).toBe("14:02 · answered");
        expect(section.get("[data-login]").text()).toBe(
            "logged in with your Claude account · expires on 15.01.2027",
        );
        expect(section.find("[data-built-in-models]").exists()).toBe(false);
        const [fiveHours, sevenDays] = section.findAll("[data-usage-bar]");
        expect(fiveHours?.text()).toMatch(/^5-hour window\s*37 % used$/);
        expect(sevenDays?.text()).toMatch(/^7-day window\s*15 % used$/);
    });

    it("says when a token sees only Claude Code's built-in models", async () => {
        const section = await mountSection({
            ...WORKING,
            auth_method: "oauth_token",
            grading: { model: "claude-opus-5-5", effort: "high" },
            models_from: "built_in",
            report: { ...REPORT, credential_expires_at: null },
            issue: null,
        });
        expect(section.get("[data-login]").text()).toBe("logged in with the token from .env");
        expect(section.find("[data-built-in-models]").exists()).toBe(true);
    });

    it("shows what a check found", async () => {
        const section = await mountSection({ ...WORKING, issue: null });
        const message = "Failed to authenticate. API Error: 401 OAuth access token is invalid.";
        vi.mocked(checkClaudeCode).mockResolvedValue({
            ...WORKING,
            report: { checked_at: CHECKED_AT, problem: message, using_extra_usage: false },
            issue: { kind: "failed", severity: "error", message },
        });

        await section.get("[data-check-claude]").trigger("click");
        await flushPromises();

        expect(checkClaudeCode).toHaveBeenCalledOnce();
        const alert: string = section.get("[data-claude-alert]").text();
        expect(alert).toContain("The last call to Claude Code failed");
        expect(alert).toContain(message);
        expect(section.get("[data-last-call]").text()).toBe("14:02 · failed");
        expect(section.find("[data-usage]").exists()).toBe(false);
    });
});
