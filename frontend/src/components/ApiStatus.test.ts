import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";

import { fetchHealth, type Health } from "@/api/health";
import { i18n } from "@/i18n";

import ApiStatus from "./ApiStatus.vue";

vi.mock("@/api/health"); // no real requests: each test decides what the backend "answers"

async function mountApiStatus(): Promise<string> {
    const wrapper = mount(ApiStatus, { global: { plugins: [i18n, ui] } });
    await flushPromises();
    return wrapper.text();
}

const nativeHealth: Health = {
    status: "ok",
    version: "1.2.3",
    grader_backend: "fake",
    claude_cli: null,
    dev_tools: false,
};

describe("ApiStatus", () => {
    it("shows ok with version and grader backend", async () => {
        vi.mocked(fetchHealth).mockResolvedValue(nativeHealth);
        const text = await mountApiStatus();
        expect(text).toContain("Connected");
        expect(text).toContain("v1.2.3 · grader: fake");
        expect(text).not.toContain("Claude Code");
    });

    it("shows Claude Code's version and login in Docker", async () => {
        vi.mocked(fetchHealth).mockResolvedValue({
            ...nativeHealth,
            claude_cli: {
                version: "2.1.346",
                expected_version: "2.1.346",
                logged_in: false,
                auth_method: null,
                login_expires_at: null,
            },
        });
        const text = await mountApiStatus();
        expect(text).toContain("Claude Code 2.1.346 · not logged in");
    });

    it("shows unreachable when the backend does not answer", async () => {
        vi.mocked(fetchHealth).mockResolvedValue(null);
        const text = await mountApiStatus();
        expect(text).toContain("Backend not reachable");
    });
});
