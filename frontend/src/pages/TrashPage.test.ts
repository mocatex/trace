import UApp from "@nuxt/ui/components/App.vue";
import UDashboardGroup from "@nuxt/ui/components/DashboardGroup.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import { deleteForGood, fetchTrash, restoreFromTrash, type TrashEntry } from "@/api/trash";
import { i18n } from "@/i18n";

import TrashPage from "./TrashPage.vue";

vi.mock("@/api/trash");

let wrapper: VueWrapper;

function entry(id: number, changes: Partial<TrashEntry>): TrashEntry {
    return {
        id,
        kind: "exam",
        name: "Test 1",
        exam_code: "M319-INF23A-01",
        course: "m319 · INF23a",
        deleted_at: "2026-12-29T10:00:00Z",
        students: 0,
        courses: 0,
        exams: 0,
        exams_before: 0,
        copies: 3,
        class_entry_id: null,
        ...changes,
    };
}
const CLASS = entry(1, {
    kind: "class",
    name: "INF23a",
    exam_code: null,
    course: null,
    students: 22,
    courses: 1,
    exams: 2,
    exams_before: 1,
    copies: 60,
});
const ITS_EXAM = entry(2, { class_entry_id: 1 });

async function show(...entries: TrashEntry[]): Promise<void> {
    vi.mocked(fetchTrash).mockResolvedValue(entries);
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/:any(.*)*", component: { render: () => null } }],
    });
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(UDashboardGroup, () => h(TrashPage)))),
        { global: { plugins: [i18n, ui, router] }, attachTo: document.body },
    );
    await flushPromises();
}

const restoreButton = (): HTMLButtonElement =>
    wrapper.get<HTMLButtonElement>("[data-restore]").element;
const dialog = (): HTMLElement | null => document.querySelector("[role=dialog]");

async function press(label: string): Promise<void> {
    const buttons = [...document.querySelectorAll<HTMLElement>("[role=dialog] button")];
    buttons.find((b) => b.textContent.trim() === label)?.click();
    await flushPromises();
}

describe("TrashPage", () => {
    afterEach(() => {
        wrapper.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("says what went along, and restores an exam only with its class", async () => {
        await show(CLASS, ITS_EXAM);
        const rows = wrapper.findAll("tbody tr");
        expect(rows[0]?.text()).toContain("22 students, 1 course, 2 exams");
        expect(rows[1]?.text()).toContain("3 copies");
        expect(rows[1]?.text()).toContain("Its class is in the trash too");

        await rows[1]?.trigger("click");
        expect(restoreButton().disabled).toBe(true);
        await rows[0]?.trigger("click", { metaKey: true });
        expect(restoreButton().disabled).toBe(false);
        restoreButton().click();
        await flushPromises();
        expect(vi.mocked(restoreFromTrash).mock.lastCall?.[0].toSorted()).toEqual([1, 2]);
        expect(fetchTrash).toHaveBeenCalledTimes(2);
    });

    it("deletes for good only after naming what is lost", async () => {
        await show(CLASS);
        await wrapper.get("tbody tr").trigger("click");
        await wrapper.get("[data-delete]").trigger("click");
        await flushPromises();
        expect(dialog()?.textContent).toContain("Delete INF23a for good?");
        expect(dialog()?.textContent).toContain(
            "INF23a: 22 students, 1 course, 2 exams, 1 exam deleted before (60 copies)",
        );
        await press("Cancel");
        expect(deleteForGood).not.toHaveBeenCalled();

        await wrapper.get("[data-delete]").trigger("click");
        await flushPromises();
        await press("Delete for good");
        expect(deleteForGood).toHaveBeenCalledExactlyOnceWith([1]);
    });

    it("empties the whole trash, naming only the first few", async () => {
        await show(...[1, 2, 3, 4, 5, 6, 7].map((id) => entry(id, { name: `Test ${String(id)}` })));
        await wrapper.get("[data-empty]").trigger("click");
        await flushPromises();
        expect(dialog()?.textContent).toContain("Delete 7 items for good?");
        const lines = [...(dialog()?.querySelectorAll("li") ?? [])].map((li) => li.textContent);
        expect(lines.slice(-2)).toEqual(["Test 5: 3 copies", "and 2 more"]);
        await press("Delete for good");
        expect(deleteForGood).toHaveBeenCalledExactlyOnceWith([1, 2, 3, 4, 5, 6, 7]);
    });

    it("has nothing to do while it's empty", async () => {
        await show();
        expect(wrapper.text()).toContain("The trash is empty.");
        expect(wrapper.find("[data-empty]").exists()).toBe(false);
    });
});
