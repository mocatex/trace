import UApp from "@nuxt/ui/components/App.vue";
import UDashboardGroup from "@nuxt/ui/components/DashboardGroup.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter, RouterView, type Router } from "vue-router";

import {
    fetchAi,
    fetchModels,
    hitUsageLimit,
    saveFakeGrader,
    type Ai,
    type FakeGrader,
} from "@/api/ai";
import { fetchHealth, type Health } from "@/api/health";
import { fetchActiveJobs } from "@/api/jobs";
import { fetchExamDefaults } from "@/api/settings";
import { accountModels, claudeCodeAi, fakeAi } from "@/components/ai/testing";
import { i18n } from "@/i18n";
import { routes } from "@/router";

vi.mock("@/api/ai");
vi.mock("@/api/health");
vi.mock("@/api/settings");
vi.mock("@/api/jobs");
vi.mock("@/api/updates");

const OPTIONS: FakeGrader = {
    delay_seconds: 1,
    flag_percent: 10,
    invalid_percent: 5,
    usage_limit_until: null,
};
const FAKE: Ai = fakeAi({ fake: OPTIONS });

let wrapper: VueWrapper | undefined;
let router: Router;

async function mountPage(ai: Ai, path: string = "/settings/ai", devTools = false): Promise<void> {
    vi.mocked(fetchHealth).mockResolvedValue({ dev_tools: devTools } as Health);
    vi.mocked(fetchExamDefaults).mockReturnValue(new Promise(() => undefined)); // not needed here
    vi.mocked(fetchActiveJobs).mockResolvedValue([]);
    vi.mocked(fetchAi).mockResolvedValue(ai);
    vi.mocked(fetchModels).mockResolvedValue(accountModels());
    router = createRouter({
        history: createMemoryHistory(),
        routes: routes.filter((route) => route.path === "/settings"),
    });
    await router.push(path);
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(UDashboardGroup, () => h(RouterView)))),
        { global: { plugins: [i18n, ui, router] }, attachTo: document.body },
    );
    await flushPromises();
}

function find(selector: string): HTMLElement | null {
    return document.querySelector<HTMLElement>(selector);
}

function tabs(): string[] {
    return [...document.querySelectorAll("[data-settings-tabs] [role='tab']")].map((tab) =>
        tab.textContent.trim(),
    );
}

describe("SettingsPage: tabs", () => {
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("opens General by default, and each tab at its own address", async () => {
        await mountPage(claudeCodeAi(), "/settings");
        expect(router.currentRoute.value.path).toBe("/settings/general");
        expect(tabs()).toEqual(["General", "AI", "New exams"]); // no Developer without data-dev/
        expect(document.body.textContent).toContain("Appearance");

        const ai = [...document.querySelectorAll<HTMLElement>("[role='tab']")].find(
            (tab) => tab.textContent.trim() === "AI",
        );
        ai?.dispatchEvent(new MouseEvent("mousedown", { bubbles: true }));
        ai?.click();
        await flushPromises();

        expect(router.currentRoute.value.path).toBe("/settings/ai");
        expect(find("[data-ai]")).not.toBeNull();
        expect(find("[data-ai-models]")).not.toBeNull();
    });

    it("offers to move the data folder only where the computer can do it", async () => {
        const folder = { system: "mac", path: "/Users/kim/TRACE-data", key: "42" };
        for (const canUpdate of [true, false]) {
            await mountPage(claudeCodeAi(), "/settings/ai");
            vi.mocked(fetchHealth).mockResolvedValue({
                data_folder: { ...folder, can_update: canUpdate },
            } as Health);
            await router.push("/settings/general");
            await flushPromises();
            const link = find("[data-move-folder]")?.getAttribute("href") ?? null;
            expect(link).toBe(canUpdate ? "trace://move/42" : null);
            wrapper?.unmount();
        }
    });

    it("offers Developer only with data-dev/", async () => {
        await mountPage(claudeCodeAi(), "/settings/developer", true);
        expect(tabs()).toEqual(["General", "AI", "New exams", "Developer"]);
        expect(document.body.textContent).toContain("Start demo job");
        wrapper?.unmount();

        await mountPage(claudeCodeAi(), "/settings/developer", false);
        expect(router.currentRoute.value.path).toBe("/settings/general");
    });
});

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
