import UApp from "@nuxt/ui/components/App.vue";
import UDashboardGroup from "@nuxt/ui/components/DashboardGroup.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter, type Router } from "vue-router";

import { deleteModules, fetchModules } from "@/api/modules";
import { i18n } from "@/i18n";

import ModulesPage from "./ModulesPage.vue";

vi.mock("@/api/modules"); // no real requests: the test decides what the backend "answers"

let router: Router;
let wrapper: VueWrapper | undefined;

/** The page as in App.vue: inside UApp (tooltips, toasts) and a dashboard group. */
async function mountPage(): Promise<VueWrapper> {
    router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/modules/:id", component: { render: () => null } }],
    });
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(UDashboardGroup, () => h(ModulesPage)))),
        { global: { plugins: [i18n, ui, router] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

describe("ModulesPage", () => {
    beforeAll(async () => {
        await import("@nuxt/ui/components/Toast.vue"); // loaded on first use otherwise
    });
    beforeEach(() => {
        vi.mocked(fetchModules).mockResolvedValue([
            {
                id: 1,
                code: "m319",
                name: "Applikationen entwerfen und entwickeln",
                archived_at: null,
                course_count: 2,
            },
            { id: 2, code: "m431", name: null, archived_at: null, course_count: 0 },
        ]);
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
    });

    it("selects like Finder: click one, Cmd-click another, double-click opens", async () => {
        const page = await mountPage();
        const rows = page.findAll("tbody tr");
        expect(rows.map((row) => row.text())).toEqual([
            expect.stringContaining("m319"),
            expect.stringContaining("m431"),
        ]);
        const [m319, m431] = rows;
        if (!m319 || !m431) {
            throw new Error("rows missing");
        }

        await m319.trigger("click");
        await m431.trigger("click", { metaKey: true });
        expect(rows.map((row) => row.attributes("data-selected"))).toEqual(["true", "true"]);
        expect(page.text()).toContain("Archive (2)"); // the toolbar's batch actions
        expect(page.text()).toContain("Delete (2)");

        await m431.trigger("click"); // a plain click selects only this one
        expect(rows.map((row) => row.attributes("data-selected"))).toEqual(["false", "true"]);

        await m431.trigger("click", { detail: 2 }); // the second click of a double-click
        await flushPromises();
        expect(router.currentRoute.value.path).toBe("/modules/2");
    });

    it("arrow keys move the selection and the keyboard focus", async () => {
        const page = await mountPage();
        const rows = page.findAll("tbody tr");
        const [m319, m431] = rows;
        if (!m319 || !m431) {
            throw new Error("rows missing");
        }

        await m319.trigger("click");
        await m319.trigger("keydown", { key: "ArrowDown" });

        expect(rows.map((row) => row.attributes("data-selected"))).toEqual(["false", "true"]);
        expect(document.activeElement).toBe(m431.element);
    });

    it("right-click selects the row and shows its actions", async () => {
        const page = await mountPage();
        const rows = page.findAll("tbody tr");
        const [m319, m431] = rows;
        if (!m319 || !m431) {
            throw new Error("rows missing");
        }
        await m431.trigger("click");

        await m319.trigger("contextmenu", { clientX: 10, clientY: 10 });
        await flushPromises();

        expect(rows.map((row) => row.attributes("data-selected"))).toEqual(["true", "false"]);
        const menu = document.body.querySelector("[role='menu']");
        expect(menu?.textContent).toContain("Archive");
        expect(menu?.textContent).toContain("Used by a course: can't be deleted");
    });

    it("the Delete key on a module in use says why, without deleting or asking", async () => {
        const page = await mountPage();
        const m319 = page.find("tbody tr");

        await m319.trigger("click");
        await m319.trigger("keydown", { key: "Delete" });
        await flushPromises();
        await new Promise((resolve) => setTimeout(resolve, 50)); // the toast appears
        await flushPromises();

        expect(document.body.textContent).toContain("Modules used by a course can't be deleted");
        expect(document.body.querySelector("[role='alertdialog']")).toBeNull();
        expect(deleteModules).not.toHaveBeenCalled();
    });
});
