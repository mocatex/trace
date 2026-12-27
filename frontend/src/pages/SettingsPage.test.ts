import UApp from "@nuxt/ui/components/App.vue";
import UDashboardGroup from "@nuxt/ui/components/DashboardGroup.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import { fetchAi, hitUsageLimit, saveFakeGrader, type Ai, type FakeGrader } from "@/api/ai";
import { fetchHealth, type Health } from "@/api/health";
import { fetchExamDefaults } from "@/api/settings";
import { claudeCodeAi, fakeAi } from "@/components/ai/testing";
import { i18n } from "@/i18n";

import SettingsPage from "./SettingsPage.vue";

vi.mock("@/api/ai");
vi.mock("@/api/health");
vi.mock("@/api/settings");
vi.mock("@/api/jobs");

const OPTIONS: FakeGrader = {
    delay_seconds: 1,
    flag_percent: 10,
    invalid_percent: 5,
    usage_limit_until: null,
};
const FAKE: Ai = fakeAi({ fake: OPTIONS });

let wrapper: VueWrapper | undefined;

async function mountPage(ai: Ai): Promise<void> {
    vi.mocked(fetchHealth).mockResolvedValue({ dev_tools: false } as Health);
    vi.mocked(fetchExamDefaults).mockReturnValue(new Promise(() => undefined)); // not needed here
    vi.mocked(fetchAi).mockResolvedValue(ai);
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

describe("SettingsPage: the fake grader's options", () => {
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.useRealTimers();
        vi.clearAllMocks();
    });

    it("are only shown while TRACE runs with the fake grader", async () => {
        await mountPage(claudeCodeAi());
        expect(find("[data-ai]")).not.toBeNull();
        expect(find("[data-fake-grader]")).toBeNull();
    });

    it("saves a change, and hits the usage limit on request", async () => {
        vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
        vi.setSystemTime(new Date(2026, 11, 27, 14, 0));
        vi.mocked(saveFakeGrader).mockImplementation((input) =>
            Promise.resolve(fakeAi({ fake: { ...OPTIONS, ...input } })),
        );
        await mountPage(FAKE);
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

        vi.mocked(hitUsageLimit).mockResolvedValue(
            fakeAi({
                fake: {
                    ...OPTIONS,
                    usage_limit_until: new Date(2026, 11, 27, 14, 1).toISOString(),
                },
            }),
        );
        find("[data-hit-limit]")?.click();
        await flushPromises();
        expect(find("[data-limit-note]")?.textContent.trim()).toBe(
            "Usage limit until 14:01: a running run pauses and goes on by itself after that.",
        );
    });
});
