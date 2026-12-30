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
    ai: { provider: "fake", version: null, credentials: "not_needed", issue: null },
    dev_tools: false,
    data_folder: null,
};

const inDocker: Health["ai"] = {
    provider: "claude_code",
    version: "2.1.346",
    credentials: "token",
    issue: null,
};

describe("ApiStatus", () => {
    it("shows ok with the version, and the fake grader by its name", async () => {
        vi.mocked(fetchHealth).mockResolvedValue(nativeHealth);
        const wrapper = await mountWrapper();
        expect(wrapper.text()).toContain("Connected");
        expect(wrapper.text()).toContain("v1.2.3");
        expect(wrapper.get("[data-ai-name]").text()).toBe("Fake grader");
        expect(wrapper.find("[data-ai-ok]").exists()).toBe(false); // nothing to log in
        expect(wrapper.find("[data-dev]").exists()).toBe(false);
    });

    it("marks the development version, which can run next to the real one", async () => {
        vi.mocked(fetchHealth).mockResolvedValue({ ...nativeHealth, dev_tools: true });
        expect((await mountWrapper()).get("[data-dev]").text()).toBe("Dev");
    });

    it("shows Claude Code with a tick in Docker, its version on hover", async () => {
        vi.mocked(fetchHealth).mockResolvedValue({ ...nativeHealth, ai: inDocker });
        const wrapper = await mountWrapper();
        const name = wrapper.get("[data-ai-name]");
        expect(name.text()).toBe("Claude Code");
        expect(name.attributes("title")).toBe("Claude Code 2.1.346");
        expect(wrapper.get("[data-ai-ok]").text()).toBe("logged in"); // for screen readers
        expect(wrapper.find("[data-ai-issue]").exists()).toBe(false);
    });

    it("links what to fix about the AI provider to its settings", async () => {
        vi.mocked(fetchHealth).mockResolvedValue({
            ...nativeHealth,
            ai: {
                ...inDocker,
                issue: {
                    kind: "expires_soon",
                    severity: "warning",
                    expires_at: "2027-01-15T03:07:08Z",
                },
            },
        });
        const wrapper = await mountWrapper();
        const link = wrapper.get("[data-ai-issue]");
        expect(link.text()).toBe("token expires 15.01.2027");
        expect(link.attributes("href")).toBe("/settings/ai");
        expect(link.classes()).toContain("text-warning");
    });

    it("shows a failed call as an error", async () => {
        vi.mocked(fetchHealth).mockResolvedValue({
            ...nativeHealth,
            ai: { ...inDocker, issue: { kind: "failed", severity: "error", message: "401" } },
        });
        const wrapper = await mountWrapper();
        const link = wrapper.get("[data-ai-issue]");
        expect(link.text()).toBe("last call failed");
        expect(link.classes()).toContain("text-error");
    });

    it("shows unreachable when the backend does not answer", async () => {
        vi.mocked(fetchHealth).mockResolvedValue(null);
        const text = await mountApiStatus();
        expect(text).toContain("Backend not reachable");
    });
});
