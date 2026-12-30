import UApp from "@nuxt/ui/components/App.vue";
import UDashboardGroup from "@nuxt/ui/components/DashboardGroup.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import { fetchClasses, type ClassSummary } from "@/api/classes";
import { fetchHealth, type Health } from "@/api/health";
import { i18n } from "@/i18n";

import ClassesPage from "./ClassesPage.vue";

vi.mock("@/api/classes");
vi.mock("@/api/health");

let wrapper: VueWrapper | undefined;
afterEach(() => {
    wrapper?.unmount();
    document.body.innerHTML = "";
});

async function mountWith(active: string[], archived: string[]): Promise<VueWrapper> {
    vi.mocked(fetchHealth).mockResolvedValue({ ai: null, data_folder: null } as Health);
    vi.mocked(fetchClasses).mockImplementation((isArchived) =>
        Promise.resolve(
            (isArchived ? archived : active).map((name, id) => ({ id, name }) as ClassSummary),
        ),
    );
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/:any(.*)*", component: { render: () => null } }],
    });
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(UDashboardGroup, () => h(ClassesPage)))),
        { global: { plugins: [i18n, ui, router] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

it("shows the first steps instead of an empty list in a new TRACE", async () => {
    const page = await mountWith([], []);
    expect(page.find("[data-first-steps]").exists()).toBe(true);
    expect(page.find("table").exists()).toBe(false);
});

it.each([
    [["INF23a"], []],
    [[], ["INF20a"]],
])("shows the list once there is a class (active %j, archived %j)", async (active, archived) => {
    const page = await mountWith(active, archived);
    expect(page.find("[data-first-steps]").exists()).toBe(false);
    expect(page.find("table").exists()).toBe(true);
});
