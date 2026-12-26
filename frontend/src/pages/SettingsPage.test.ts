import UApp from "@nuxt/ui/components/App.vue";
import UDashboardGroup from "@nuxt/ui/components/DashboardGroup.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import { fetchHealth, type Health } from "@/api/health";
import {
    fetchExamDefaults,
    fetchFakeGrader,
    hitUsageLimit,
    saveFakeGrader,
    type FakeGrader,
} from "@/api/settings";
import { i18n } from "@/i18n";

import SettingsPage from "./SettingsPage.vue";

vi.mock("@/api/health");
vi.mock("@/api/settings");
vi.mock("@/api/jobs");

const FAKE: FakeGrader = {
    delay_seconds: 1,
    flag_percent: 10,
    invalid_percent: 5,
    usage_limit_until: null,
};

let wrapper: VueWrapper | undefined;

async function mountPage(grader: Health["grader_backend"]): Promise<void> {
    vi.mocked(fetchHealth).mockResolvedValue({ grader_backend: grader } as Health);
    vi.mocked(fetchExamDefaults).mockReturnValue(new Promise(() => undefined)); // not needed here
    vi.mocked(fetchFakeGrader).mockResolvedValue(FAKE);
    const router = createRouter({ history: createMemoryHistory(), routes: [] });
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(UDashboardGroup, () => h(SettingsPage)))),
        { global: { plugins: [i18n, ui, router] }, attachTo: document.body },
    );
    await flushPromises();
}

function find(selector: string): HTMLElement | null {
    return document.querySelector<HTMLElement>(selector);
}

describe("SettingsPage: fake grader", () => {
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.useRealTimers();
        vi.clearAllMocks();
    });

    it("is only shown while TRACE runs with the fake grader", async () => {
        await mountPage("cli");
        expect(find("[data-fake-grader]")).toBeNull();
        expect(fetchFakeGrader).not.toHaveBeenCalled();
    });

    it("saves a change, and hits the usage limit on request", async () => {
        vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
        vi.setSystemTime(new Date(2026, 11, 27, 14, 0));
        vi.mocked(saveFakeGrader).mockImplementation((input) =>
            Promise.resolve({ ...FAKE, ...input }),
        );
        await mountPage("fake");
        const delay = find("input[data-fake-delay]") as HTMLInputElement | null;
        expect(delay?.value).toBe("1");

        const increment = delay?.parentElement?.querySelector("button[aria-label='Increment']");
        increment?.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true })); // 1 → 1.5 s
        increment?.dispatchEvent(new PointerEvent("pointerup", { bubbles: true }));
        await vi.advanceTimersByTimeAsync(500);
        expect(saveFakeGrader).toHaveBeenCalledWith({
            delay_seconds: 1.5,
            flag_percent: 10,
            invalid_percent: 5,
        });
        expect(find("[data-fake-grader]")?.textContent).toContain("Saved");

        vi.mocked(hitUsageLimit).mockResolvedValue({
            ...FAKE,
            usage_limit_until: new Date(2026, 11, 27, 14, 1).toISOString(),
        });
        find("[data-hit-limit]")?.click();
        await flushPromises();
        expect(find("[data-limit-note]")?.textContent.trim()).toBe(
            "Usage limit until 14:01: a running run pauses and goes on by itself after that.",
        );
    });
});
