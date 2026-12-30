import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import {
    checkAi,
    fetchAi,
    fetchModels,
    finishLogin,
    logout,
    saveClaudeCode,
    startLogin,
    type Ai,
    type Models,
} from "@/api/ai";
import {
    accountModels,
    builtInModels,
    claudeCodeAi,
    fakeAi,
    tokenAi,
} from "@/components/ai/testing";
import { i18n } from "@/i18n";

import AiTab from "./AiTab.vue";

vi.mock("@/api/ai");

let wrapper: VueWrapper | undefined;

async function mountTab(answer: Ai, models: Models = accountModels()): Promise<void> {
    vi.mocked(fetchAi).mockResolvedValue(answer);
    vi.mocked(fetchModels).mockResolvedValue(models);
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(AiTab))),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
}

function find(selector: string): HTMLElement | null {
    return document.querySelector<HTMLElement>(selector);
}

function text(selector: string): string {
    return find(selector)?.textContent.trim() ?? "";
}

async function click(selector: string): Promise<void> {
    find(selector)?.click();
    await flushPromises();
}

// The times in these tests are on 27.12.2026, shown without a date only on that day.
beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 11, 27, 14, 30));
});

afterEach(() => {
    vi.useRealTimers();
    wrapper?.unmount();
    document.body.innerHTML = "";
    vi.resetAllMocks();
});

describe("Settings → AI", () => {
    it("says where Claude Code runs when TRACE was started without Docker", async () => {
        await mountTab(
            claudeCodeAi({
                available: false,
                version: null,
                credentials: "none",
                report: null,
                issue: { kind: "unavailable", severity: "error" },
            }),
        );
        expect(text("[data-ai-alert]")).toContain(
            "Claude Code runs only in TRACE's Docker container",
        );
        expect(find("[data-check-ai]")).toBeNull();
        expect(find("[data-log-in]")).toBeNull();
        expect(find("[data-ai-models]")).toBeNull();
        expect(find("[data-ai-usage]")).toBeNull();
        expect(fetchModels).not.toHaveBeenCalled();
    });

    it("shows how far Claude Code's download is after the first start, then the login", async () => {
        vi.useFakeTimers();
        const downloading = {
            kind: "downloading",
            severity: "warning",
            message: "45 %",
        } as const;
        await mountTab(claudeCodeAi({ version: null, credentials: "none", issue: downloading }));
        expect(text("[data-ai-alert]")).toContain("Claude Code is being downloaded (45 %)");
        expect(find("[data-log-in]")).toBeNull();
        expect(fetchModels).not.toHaveBeenCalled();

        vi.mocked(fetchAi).mockResolvedValue(claudeCodeAi({ credentials: "none", report: null }));
        await vi.advanceTimersByTimeAsync(2500);
        expect(find("[data-log-in]")).not.toBeNull();
        expect(find("[data-ai-alert]")).toBeNull();
        vi.mocked(fetchAi).mockClear();
        await vi.advanceTimersByTimeAsync(10_000);
        expect(fetchAi).not.toHaveBeenCalled(); // no more asking
    });

    it("shows the connection, the models and the usage windows", async () => {
        await mountTab(claudeCodeAi());
        expect(text("[data-provider]")).toBe("Claude Code 2.1.346");
        expect(text("[data-login]")).toBe(
            "logged in with your Claude account · expires on 15.01.2027",
        );
        expect(text("[data-task='grading'] [data-model]")).toBe("Opus 5.6");
        expect(text("[data-task='grading'] [data-effort]")).toBe("High");
        expect(text("[data-task='preparing'] [data-model]")).toBe("Sonnet 5.6");
        expect(text("[data-last-call]")).toBe("14:02 · answered");
        const [fiveHours, sevenDays] = document.querySelectorAll("[data-usage-bar]");
        expect(fiveHours?.textContent.trim()).toMatch(/^5-hour window\s*37 % used$/);
        expect(sevenDays?.textContent.trim()).toMatch(/^7-day window\s*15 % used$/);
        expect(find("[data-log-out]")).not.toBeNull();
        expect(find("[data-log-in]")).toBeNull(); // logged in already
        expect(find("[data-built-in-models]")).toBeNull();
        expect(find("[data-token-date]")).toBeNull();
    });

    it("with the token: its built-in models, logging in instead, and its date", async () => {
        await mountTab(tokenAi(), builtInModels());
        expect(text("[data-login]")).toBe("logged in with the token from .env");
        expect(find("[data-built-in-models]")).not.toBeNull();
        expect(text("[data-log-in]")).toBe("Log in with Claude");
        expect(find("[data-token-date]")).not.toBeNull();
        expect(find("[data-log-out]")).toBeNull();
    });

    it("tells how to fix an expiring token, and an expiring login", async () => {
        const expiring = {
            kind: "expires_soon",
            severity: "warning",
            expires_at: "2027-01-15T03:07:08Z",
        } as const;
        await mountTab(tokenAi({ issue: expiring }), builtInModels());
        expect(text("[data-ai-alert]")).toContain("The token in .env expires on 15.01.2027");
        expect(text("[data-ai-alert]")).toContain("claude setup-token");
        wrapper?.unmount();

        await mountTab(claudeCodeAi({ issue: expiring }));
        expect(text("[data-ai-alert]")).toContain("Claude Code's login expires on 15.01.2027");
        expect(text("[data-ai-alert]")).toContain("Log in again below before then");
    });

    it("shows what a check found", async () => {
        await mountTab(claudeCodeAi());
        const message = "Failed to authenticate. API Error: 401 OAuth access token is invalid.";
        vi.mocked(checkAi).mockResolvedValue(
            claudeCodeAi({
                report: {
                    checked_at: new Date(2026, 11, 27, 14, 2).toISOString(),
                    problem: message,
                    using_extra_usage: false,
                },
                issue: { kind: "failed", severity: "error", message },
            }),
        );

        await click("[data-check-ai]");

        expect(checkAi).toHaveBeenCalledOnce();
        expect(text("[data-ai-alert]")).toContain("The last call to Claude Code failed");
        expect(text("[data-ai-alert]")).toContain(message);
        expect(text("[data-last-call]")).toBe("14:02 · failed");
        expect(find("[data-usage]")).toBeNull();
    });

    it("checks the connection right after logging in, and lists the account's models", async () => {
        await mountTab(tokenAi(), builtInModels());
        const link = {
            url: "https://claude.ai/oauth/authorize?made-up",
            expires_at: "2026-12-27T15:10:00Z",
        };
        vi.mocked(startLogin).mockResolvedValue(tokenAi({ login: link }));
        vi.mocked(finishLogin).mockResolvedValue(claudeCodeAi({ report: null }));
        vi.mocked(checkAi).mockResolvedValue(claudeCodeAi());

        await click("[data-log-in]");
        const code = find("input[data-login-code]") as HTMLInputElement;
        code.value = "good-code#state";
        code.dispatchEvent(new Event("input"));
        await flushPromises();
        await click("[data-login-submit]");

        expect(finishLogin).toHaveBeenCalledWith("good-code#state");
        expect(checkAi).toHaveBeenCalledOnce();
        expect(text("[data-login]")).toContain("logged in with your Claude account");
        expect(find("[data-login-panel]")).toBeNull();
        expect(find("[data-usage]")).not.toBeNull();
        vi.mocked(fetchModels).mockResolvedValue(accountModels());
    });

    it("asks before logging out", async () => {
        await mountTab(claudeCodeAi());
        vi.mocked(logout).mockResolvedValue(tokenAi());

        await click("[data-log-out]");
        const confirmButton = [...document.querySelectorAll<HTMLButtonElement>("button")].find(
            (button) =>
                button.textContent.trim() === "Log out" && !button.hasAttribute("data-log-out"),
        );
        expect(document.body.textContent).toContain("Log out of Claude?");
        confirmButton?.click();
        await flushPromises();

        expect(logout).toHaveBeenCalledOnce();
        expect(text("[data-login]")).toBe("logged in with the token from .env");
    });

    it("allows paid extra usage, keeping the token's date", async () => {
        await mountTab(
            tokenAi({
                claude_code: {
                    allow_extra_usage: false,
                    token_created_on: "2026-03-01",
                    token_expires_at: "2027-03-01",
                },
            }),
            builtInModels(),
        );
        expect(text("[data-no-usage]")).toContain("Known after the first call");
        vi.mocked(saveClaudeCode).mockImplementation((input) =>
            Promise.resolve(
                tokenAi({
                    claude_code: { ...input, token_expires_at: "2027-03-01" },
                }),
            ),
        );

        await click("button[data-allow-extra]");

        expect(saveClaudeCode).toHaveBeenCalledWith({
            allow_extra_usage: true,
            token_created_on: "2026-03-01",
        });
        expect(find("[data-ai-usage] [data-saved]")).not.toBeNull();
        expect(find("button[data-allow-extra]")?.getAttribute("aria-checked")).toBe("true");
    });

    it("the fake grader: only its options", async () => {
        await mountTab(fakeAi());
        expect(text("[data-provider]")).toBe("Fake grader");
        expect(find("[data-fake-grader]")).not.toBeNull();
        expect(find("[data-login]")).toBeNull();
        expect(find("[data-check-ai]")).toBeNull();
        expect(find("[data-ai-models]")).toBeNull();
        expect(find("[data-ai-usage]")).toBeNull();
    });
});
