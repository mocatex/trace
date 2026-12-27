import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { fetchHealth, type Health } from "@/api/health";
import { i18n } from "@/i18n";

import ApiStatus from "./ApiStatus.vue";

vi.mock("@/api/health"); // no real requests: each test decides what the backend "answers"

async function mountApiStatus(): Promise<string> {
    return (await mountWrapper()).text();
}

async function mountWrapper(): Promise<ReturnType<typeof mount>> {
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/:any(.*)*", component: { render: () => null } }],
    });
    const wrapper = mount(ApiStatus, { global: { plugins: [i18n, ui, router] } });
    await flushPromises();
    return wrapper;
}

const nativeHealth: Health = {
    status: "ok",
    version: "1.2.3",
    grader_backend: "fake",
    claude_cli: null,
    claude_issue: null,
    dev_tools: false,
};

const inDocker: Health["claude_cli"] = {
    version: "2.1.346",
    expected_version: "2.1.346",
    logged_in: true,
    auth_method: "oauth_token",
    login_expires_at: null,
};

describe("ApiStatus", () => {
    it("shows ok with version and grader backend", async () => {
        vi.mocked(fetchHealth).mockResolvedValue(nativeHealth);
        const text = await mountApiStatus();
        expect(text).toContain("Connected");
        expect(text).toContain("v1.2.3 · grader: fake");
        expect(text).not.toContain("Claude Code");
    });

    it("shows Claude Code's version and login in Docker, each on its own line", async () => {
        vi.mocked(fetchHealth).mockResolvedValue({ ...nativeHealth, claude_cli: inDocker });
        const wrapper = await mountWrapper();
        expect(wrapper.get("[data-claude-name]").text()).toBe("Claude Code 2.1.346");
        expect(wrapper.get("[data-claude-ok]").text()).toBe("logged in");
        expect(wrapper.find("[data-claude-issue]").exists()).toBe(false);
    });

    it("links what to fix about Claude Code to its settings", async () => {
        vi.mocked(fetchHealth).mockResolvedValue({
            ...nativeHealth,
            claude_cli: inDocker,
            claude_issue: {
                kind: "expires_soon",
                severity: "warning",
                expires_at: "2027-01-15T03:07:08Z",
            },
        });
        const wrapper = await mountWrapper();
        const link = wrapper.get("[data-claude-issue]");
        expect(link.text()).toBe("login expires 15.01.2027");
        expect(link.attributes("href")).toBe("/settings#claude-code");
        expect(link.classes()).toContain("text-warning");
    });

    it("shows a failed call as an error", async () => {
        vi.mocked(fetchHealth).mockResolvedValue({
            ...nativeHealth,
            claude_cli: inDocker,
            claude_issue: { kind: "failed", severity: "error", message: "API Error: 401" },
        });
        const wrapper = await mountWrapper();
        const link = wrapper.get("[data-claude-issue]");
        expect(link.text()).toBe("last call failed");
        expect(link.classes()).toContain("text-error");
    });

    it("shows unreachable when the backend does not answer", async () => {
        vi.mocked(fetchHealth).mockResolvedValue(null);
        const text = await mountApiStatus();
        expect(text).toContain("Backend not reachable");
    });
});
