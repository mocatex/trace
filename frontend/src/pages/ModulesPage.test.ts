import UApp from "@nuxt/ui/components/App.vue";
import UDashboardGroup from "@nuxt/ui/components/DashboardGroup.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import { fetchModules } from "@/api/modules";
import { i18n } from "@/i18n";

import ModulesPage from "./ModulesPage.vue";

vi.mock("@/api/modules"); // no real requests: the test decides what the backend "answers"

/** The page as in App.vue: inside UApp (tooltips, toasts) and a dashboard group. */
async function mountPage(): Promise<VueWrapper> {
    const router = createRouter({ history: createMemoryHistory(), routes: [] });
    const wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(UDashboardGroup, () => h(ModulesPage)))),
        { global: { plugins: [i18n, ui, router] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

describe("ModulesPage", () => {
    it("lists modules; only unused ones can be selected for deleting", async () => {
        vi.mocked(fetchModules).mockResolvedValue([
            {
                id: 1,
                code: "m319",
                name: "Applikationen entwerfen und entwickeln",
                course_count: 2,
            },
            { id: 2, code: "m431", name: null, course_count: 0 },
        ]);

        const wrapper = await mountPage();
        const rows = wrapper.findAll("tbody tr");

        expect(rows.map((row) => row.text())).toEqual([
            expect.stringContaining("m319"),
            expect.stringContaining("m431"),
        ]);
        const checkboxes = wrapper.findAll("tbody button[role='checkbox']");
        expect(checkboxes.map((box) => box.attributes("disabled") !== undefined)).toEqual([
            true,
            false,
        ]);
    });
});
