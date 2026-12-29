import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type DOMWrapper, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import type { Exam } from "@/api/exams";
import {
    fetchVetoes,
    importVetoes,
    removeVeto,
    type ImportResult,
    type VetoItem,
} from "@/api/vetoes";
import { i18n } from "@/i18n";

import ContestedPanel from "./ContestedPanel.vue";

vi.mock("@/api/vetoes", async (original) => ({
    ...(await original()),
    fetchVetoes: vi.fn(),
    importVetoes: vi.fn(),
    removeVeto: vi.fn(),
}));

const ANNA = { id: 1, last_name: "Muster", first_name: "Anna" };
const BEN = { id: 2, last_name: "Probe", first_name: "Ben" };

function item(id: number, student: typeof ANNA, changes: Partial<VetoItem> = {}): VetoItem {
    return {
        id,
        copy_id: student.id,
        student,
        exercise_id: id,
        exercise_label: String(id),
        exercise_title: null,
        reason: `Reason ${String(id)}`,
        filed_at: "2027-01-14T10:00:00Z",
        late: false,
        regraded: false,
        ...changes,
    };
}

function result(changes: Partial<ImportResult>): ImportResult {
    return {
        name: "veto.json",
        outcome: "imported",
        student: null,
        added: 0,
        changed: 0,
        filed_on: null,
        deadline: null,
        exam_code: null,
        ...changes,
    };
}

const LATE = result({
    outcome: "late",
    student: BEN,
    added: 1,
    filed_on: "2027-01-16",
    deadline: "2027-01-15",
});

let wrapper: VueWrapper;

async function show(items: VetoItem[], status: Exam["status"] = "released"): Promise<void> {
    vi.mocked(fetchVetoes).mockResolvedValue({ items });
    const exam = {
        id: 3,
        status,
        course: { school_class: { archived_at: null }, module: { archived_at: null } },
    } as unknown as Exam;
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/:any(.*)*", component: { render: () => null } }],
    });
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(ContestedPanel, { exam }))),
        { global: { plugins: [i18n, ui, router] }, attachTo: document.body },
    );
    await flushPromises();
}

const text = (element: Pick<DOMWrapper<Element>, "text">): string =>
    element.text().replaceAll(/\s+/g, " ");
const outcomes = (): string[] => wrapper.findAll("[data-outcome]").map(text);

/** Drops files with these contents. */
async function drop(...contents: string[]): Promise<void> {
    const files = contents.map((content, n) => new File([content], `veto_${String(n)}.json`));
    await wrapper
        .get("[data-drop-area]")
        .trigger("drop", { dataTransfer: { types: ["Files"], files } });
    await vi.waitFor(() => {
        expect(importVetoes).toHaveBeenCalled();
    });
    await flushPromises();
}

afterEach(() => {
    wrapper.unmount();
    document.body.innerHTML = "";
    vi.clearAllMocks();
});

describe("ContestedPanel", () => {
    it("lists per student what they contest and why", async () => {
        await show([item(1, ANNA), item(2, ANNA, { late: true }), item(3, BEN)]);
        const students = wrapper.findAll("[data-contested]");
        expect(students.map((s) => s.get("h3").text())).toEqual(["Muster Anna", "Probe Ben"]);
        expect(wrapper.findAll("[data-item]")).toHaveLength(3);
        expect(text(wrapper.get("[data-item='1']"))).toContain("Exercise 1Reason 1");
        expect(text(wrapper.get("[data-item='2']"))).toContain("Late");
    });

    it("imports dropped files and says what became of each", async () => {
        await show([]);
        vi.mocked(importVetoes).mockResolvedValue({
            items: [item(1, ANNA)],
            results: [
                result({ student: ANNA, added: 1, changed: 2 }),
                result({ outcome: "unreadable", name: "veto_1.json" }),
                result({ outcome: "other_exam", name: "x", student: null, exam_code: "M1-01" }),
            ],
        });
        await drop("one", "two", "three");
        expect(vi.mocked(importVetoes).mock.calls[0]).toEqual([
            3,
            ["one", "two", "three"].map((content, n) => ({
                name: `veto_${String(n)}.json`,
                text: content,
                accept_late: false,
            })),
        ]);
        expect(outcomes()).toEqual([
            "Muster Anna: 1 exercise newly contested, 2 reasons replaced",
            "veto_1.json: This isn't a complete file from a report",
            "veto_2.json: Belongs to the exam M1-01: import it there",
        ]);
        expect(wrapper.findAll("[data-contested]")).toHaveLength(1);
    });

    it("leaves a late file to the teacher", async () => {
        await show([]);
        vi.mocked(importVetoes).mockResolvedValueOnce({ items: [], results: [LATE] });
        await drop("late");
        expect(outcomes()[0]).toContain(
            "Probe Ben: Late: made on 16.01.2027, the deadline was 15.01.2027",
        );
        expect(wrapper.findAll("[data-contested]")).toHaveLength(0);

        vi.mocked(importVetoes).mockResolvedValueOnce({
            items: [item(1, BEN, { late: true })],
            results: [{ ...LATE, outcome: "imported" }],
        });
        await wrapper.get("[data-accept-late]").trigger("click");
        await flushPromises();
        expect(vi.mocked(importVetoes).mock.lastCall?.[1]).toEqual([
            { name: "veto_0.json", text: "late", accept_late: true },
        ]);
        expect(outcomes()).toEqual(["Probe Ben: 1 exercise newly contested"]);
        expect(wrapper.find("[data-accept-late]").exists()).toBe(false);
        expect(wrapper.findAll("[data-contested]")).toHaveLength(1);
    });

    it("imports pasted text, and keeps it if that fails", async () => {
        await show([]);
        await wrapper.get("[data-paste]").trigger("click");
        await wrapper.get("textarea").setValue("{ the text }");
        vi.mocked(importVetoes).mockRejectedValueOnce(new Error("offline"));
        await wrapper.get("[data-import-pasted]").trigger("click");
        await flushPromises();
        expect(wrapper.get<HTMLTextAreaElement>("textarea").element.value).toBe("{ the text }");

        vi.mocked(importVetoes).mockResolvedValueOnce({
            items: [],
            results: [result({ name: "", outcome: "nothing_new" })],
        });
        await wrapper.get("[data-import-pasted]").trigger("click");
        await flushPromises();
        expect(outcomes()).toEqual(["Pasted text: nothing new, imported already"]);
        expect(wrapper.find("textarea").exists()).toBe(false);
    });

    it("takes an exercise off the list after asking, but none graded again", async () => {
        await show([item(1, ANNA), item(2, ANNA, { regraded: true })]);
        expect(wrapper.find("[data-remove='2']").exists()).toBe(false);
        vi.mocked(removeVeto).mockResolvedValue({ items: [] });
        await wrapper.get("[data-remove='1']").trigger("click");
        await flushPromises();
        expect(removeVeto).not.toHaveBeenCalled();
        const buttons = [...document.querySelectorAll<HTMLElement>("[role=dialog] button")];
        buttons.find((b) => b.textContent.includes("Take off the list"))?.click();
        await flushPromises();
        expect(removeVeto).toHaveBeenCalledExactlyOnceWith(1);
        expect(wrapper.findAll("[data-contested]")).toHaveLength(0);
    });

    it("only shows the list once the exam is final", async () => {
        await show([item(1, ANNA)], "final");
        expect(wrapper.find("[data-drop-area]").exists()).toBe(false);
        expect(wrapper.find("[data-remove]").exists()).toBe(false);
    });
});
