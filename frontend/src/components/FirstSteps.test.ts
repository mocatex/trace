import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { fetchHealth, type Health } from "@/api/health";
import { i18n } from "@/i18n";

import FirstSteps from "./FirstSteps.vue";

vi.mock("@/api/health");

const FOLDER = { system: "mac", path: "/Users/kim/TRACE-data", key: "42", can_update: true };

function health(kind: string | null, message: string | null = null): Health {
    const severity = kind === "downloading" ? "warning" : "error"; // as the backend does
    const issue = kind && { kind, severity, message, expires_at: null };
    return { ai: { provider: "claude_code", issue }, data_folder: FOLDER } as unknown as Health;
}

let wrapper: VueWrapper | undefined;
afterEach(() => {
    wrapper?.unmount();
    vi.useRealTimers();
});

async function mountWith(found: Health | null): Promise<VueWrapper> {
    vi.mocked(fetchHealth).mockResolvedValue(found);
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/:any(.*)*", component: { render: () => null } }],
    });
    wrapper = mount(FirstSteps, { global: { plugins: [i18n, ui, router] } });
    await flushPromises();
    return wrapper;
}

function step(name: string): { state: string | undefined; text: string } {
    const found = wrapper?.get(`[data-step=${name}]`);
    return { state: found?.attributes("data-state"), text: found?.text() ?? "" };
}

it("follows Claude from the download to the login", async () => {
    vi.useFakeTimers();
    const page = await mountWith(health("downloading", "45 %"));
    expect(step("folder")).toMatchObject({ state: "done" });
    expect(step("folder").text).toContain("/Users/kim/TRACE-data");
    expect(step("ai").state).toBe("busy");
    expect(step("ai").text).toContain("45 %");

    vi.mocked(fetchHealth).mockResolvedValue(null); // TRACE restarts: the card stays
    await vi.advanceTimersByTimeAsync(5_000);
    expect(step("ai").state).toBe("busy");

    vi.mocked(fetchHealth).mockResolvedValue(health("not_logged_in"));
    await vi.advanceTimersByTimeAsync(5_000);
    expect(step("ai").state).toBe("open");
    expect(page.get("[data-step=ai] a").attributes("href")).toBe("/settings/ai");

    vi.mocked(fetchHealth).mockResolvedValue(health(null));
    await vi.advanceTimersByTimeAsync(5_000);
    expect(step("ai").state).toBe("done");
    expect(page.find("[data-step=ai] a").exists()).toBe(false);
});

it("starts the first class", async () => {
    const page = await mountWith(health(null));
    await page.get("[data-step=class] button").trigger("click");
    expect(page.emitted("newClass")).toHaveLength(1);
});

it("shows nothing while TRACE can't be reached", async () => {
    expect((await mountWith(null)).find("[data-first-steps]").exists()).toBe(false);
});
