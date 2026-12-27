import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import { checkAi, fetchAi, finishLogin, logout, startLogin, type Ai } from "@/api/ai";
import { i18n } from "@/i18n";

import AiSection from "./AiSection.vue";
import { claudeCodeAi, fakeAi, tokenAi } from "./testing";

vi.mock("@/api/ai");

let wrapper: VueWrapper | undefined;

async function mountSection(answer: Ai): Promise<void> {
    vi.mocked(fetchAi).mockResolvedValue(answer);
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/:any(.*)*", component: { render: () => null } }],
    });
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(AiSection))),
        { global: { plugins: [i18n, ui, router] }, attachTo: document.body },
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

afterEach(() => {
    wrapper?.unmount();
    document.body.innerHTML = "";
    vi.resetAllMocks();
});

describe("AiSection", () => {
    it("says where Claude Code runs when TRACE was started without Docker", async () => {
        await mountSection(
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
    });

    it("shows the login, the models and the usage windows", async () => {
        await mountSection(claudeCodeAi());
        expect(text("[data-provider]")).toBe("Claude Code 2.1.346");
        expect(text("[data-login]")).toBe(
            "logged in with your Claude account · expires on 15.01.2027",
        );
        expect(text("[data-grading-model]")).toBe("claude-opus-5-6 · effort high");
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
        await mountSection(tokenAi());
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
        await mountSection(tokenAi({ issue: expiring }));
        expect(text("[data-ai-alert]")).toContain("The token in .env expires on 15.01.2027");
        expect(text("[data-ai-alert]")).toContain("claude setup-token");
        wrapper?.unmount();

        await mountSection(claudeCodeAi({ issue: expiring }));
        expect(text("[data-ai-alert]")).toContain("Claude Code's login expires on 15.01.2027");
        expect(text("[data-ai-alert]")).toContain("Log in again below before then");
    });

    it("shows what a check found", async () => {
        await mountSection(claudeCodeAi());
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

    it("checks the connection right after logging in", async () => {
        await mountSection(tokenAi());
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
    });

    it("asks before logging out", async () => {
        await mountSection(claudeCodeAi());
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

    it("the fake grader: only its options", async () => {
        await mountSection(fakeAi());
        expect(text("[data-provider]")).toBe("Fake grader");
        expect(find("[data-fake-grader]")).not.toBeNull();
        expect(find("[data-login]")).toBeNull();
        expect(find("[data-check-ai]")).toBeNull();
    });
});
