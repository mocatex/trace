import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";

import { fetchHealth } from "@/api/health";
import { i18n } from "@/i18n";

import ApiStatus from "./ApiStatus.vue";

vi.mock("@/api/health"); // no real requests: each test decides what the backend "answers"

async function mountApiStatus(): Promise<string> {
    const wrapper = mount(ApiStatus, { global: { plugins: [i18n, ui] } });
    await flushPromises();
    return wrapper.text();
}

describe("ApiStatus", () => {
    it("shows ok with version and grader backend", async () => {
        vi.mocked(fetchHealth).mockResolvedValue({
            status: "ok",
            version: "1.2.3",
            grader_backend: "fake",
        });
        const text = await mountApiStatus();
        expect(text).toContain("API: ok");
        expect(text).toContain("Version 1.2.3 · grader: fake");
    });

    it("shows unreachable when the backend does not answer", async () => {
        vi.mocked(fetchHealth).mockResolvedValue(null);
        const text = await mountApiStatus();
        expect(text).toContain("API: unreachable");
    });
});
