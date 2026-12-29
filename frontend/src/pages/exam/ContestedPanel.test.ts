import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type DOMWrapper, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import type { Exam } from "@/api/exams";
import { fetchFinal, finishExam, reopenExam, type Final } from "@/api/final";
import {
    compareVetoes,
    fetchVeto,
    fetchVetoes,
    importVetoes,
    regradeVeto,
    removeVeto,
    type ImportResult,
    type VetoAnswer,
    type VetoItem,
    type Vetoes,
} from "@/api/vetoes";
import { i18n } from "@/i18n";

import ContestedPanel from "./ContestedPanel.vue";

vi.mock("@/api/vetoes", async (original) => ({
    ...(await original()),
    compareVetoes: vi.fn(),
    fetchVeto: vi.fn(),
    fetchVetoes: vi.fn(),
    importVetoes: vi.fn(),
    regradeVeto: vi.fn(),
    removeVeto: vi.fn(),
}));
vi.mock("@/api/final", async (original) => ({
    ...(await original()),
    fetchFinal: vi.fn(),
    finishExam: vi.fn(),
    reopenExam: vi.fn(),
}));
vi.mock("@/api/exercises", async (original) => ({
    ...(await original()),
    fetchExercise: vi.fn(() => new Promise(() => undefined)), // its own component
}));

function item(id: number, copy: number, changes: Partial<VetoItem> = {}): VetoItem {
    return {
        id,
        copy_id: copy + 100,
        copy_number: copy,
        exercise_id: id,
        exercise_label: String(id),
        exercise_title: null,
        variant: null,
        max_points: 4,
        reason: `Reason ${String(id)}`,
        filed_at: "2027-01-14T10:00:00Z",
        late: false,
        state: "open",
        points: null,
        ...changes,
    };
}

function result(changes: Partial<ImportResult>): ImportResult {
    return {
        name: "veto.json",
        outcome: "imported",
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
    added: 1,
    filed_on: "2027-01-16",
    deadline: "2027-01-15",
});

function answer(id: number): VetoAnswer {
    return {
        id,
        copy_number: id,
        exercise_id: id,
        reason: `Look at line ${String(id)}`,
        max_points: 4,
        point_step: 0.5,
        criteria: [{ id: "c1", description: "Loop", max_points: 4 }],
        parts: [],
        given: null,
    };
}

/** The slide-over is outside the wrapper. */
function panel(selector: string): HTMLElement {
    const found = document.querySelector<HTMLElement>(selector);
    if (!found) {
        throw new Error(`No ${selector}`);
    }
    return found;
}
function type(field: HTMLInputElement | HTMLTextAreaElement, value: string): void {
    field.value = value;
    field.dispatchEvent(new Event("input"));
    field.dispatchEvent(new Event("change"));
}
async function save(): Promise<void> {
    (panel("[data-own-form]") as HTMLFormElement).requestSubmit();
    await flushPromises();
}

const moved = vi.fn();
let wrapper: VueWrapper;

/** The button of the open question. */
async function sayYes(label: string): Promise<void> {
    const buttons = [...document.querySelectorAll<HTMLElement>("[role=dialog] button")];
    buttons.find((b) => b.textContent.trim() === label)?.click();
    await flushPromises();
}

const FINAL: Final = {
    copies: [1, 2].map((id) => ({
        copy_id: id,
        student: { id, last_name: ["Berg", "Zeller"][id - 1] ?? "", first_name: "Kim" },
        variant: null,
        answers: [{ exercise_id: 1, label: "1", max_points: 4, points: 2.5, vetoed: id === 2 }],
        points: 2.5,
        max_points: 4,
        mark: 4.13,
        contested: id === 2,
        report: { file_name: "x.html", sent_at: id === 2 ? "2027-02-01T10:00:00Z" : null },
    })),
    absent: [{ id: 9, last_name: "Muster", first_name: "Anna" }],
};

async function show(
    items: VetoItem[],
    status: Exam["status"] = "released",
    marks: Vetoes["marks"] = [],
    until: string | null = null,
): Promise<void> {
    vi.mocked(fetchVetoes).mockResolvedValue({ items, marks, contest_until: until });
    const exam = {
        id: 3,
        status,
        progress: { reports_to_send: 0 },
        archived_at: null,
        course: { school_class: { archived_at: null }, module: { archived_at: null } },
    } as unknown as Exam;
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/:any(.*)*", component: { render: () => null } }],
    });
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(ContestedPanel, { exam, onMoved: moved }))),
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
    it("lists per exercise which copies contest it and why, without names", async () => {
        const first = { exercise_id: 1, exercise_label: "1", exercise_title: "Loops" };
        await show([item(1, 1, first), item(2, 3, { ...first, late: true }), item(3, 1)]);
        const exercises = wrapper.findAll("[data-contested]");
        expect(exercises.map((e) => e.get("h3").text())).toEqual([
            "Exercise 1 · Loops",
            "Exercise 3",
        ]);
        expect(exercises[0]?.findAll("[data-item]")).toHaveLength(2);
        expect(text(wrapper.get("[data-item='1']"))).toContain("Copy 1Reason 1");
        expect(text(wrapper.get("[data-item='2']"))).toContain("Late");
        expect(wrapper.find("[data-change]").exists()).toBe(false);
    });

    it("imports dropped files and says what became of each", async () => {
        await show([]);
        vi.mocked(importVetoes).mockResolvedValue({
            items: [item(1, 1)],
            marks: [],
            contest_until: null,
            results: [
                result({ added: 1, changed: 2 }),
                result({ outcome: "unreadable", name: "veto_1.json" }),
                result({ outcome: "other_exam", name: "x", exam_code: "M1-01" }),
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
            "veto_0.json: 1 exercise newly contested, 2 reasons replaced",
            "veto_1.json: This isn't a complete file from a report",
            "veto_2.json: Belongs to the exam M1-01: import it there",
        ]);
        expect(wrapper.findAll("[data-contested]")).toHaveLength(1);
    });

    it("leaves a late file to the teacher", async () => {
        await show([]);
        vi.mocked(importVetoes).mockResolvedValueOnce({
            items: [],
            marks: [],
            contest_until: null,
            results: [LATE],
        });
        await drop("late");
        expect(outcomes()[0]).toContain(
            "veto_0.json: Late: made on 16.01.2027, the deadline was 15.01.2027",
        );
        expect(wrapper.findAll("[data-contested]")).toHaveLength(0);

        vi.mocked(importVetoes).mockResolvedValueOnce({
            items: [item(1, 2, { late: true })],
            marks: [],
            contest_until: null,
            results: [{ ...LATE, outcome: "imported" }],
        });
        await wrapper.get("[data-accept-late]").trigger("click");
        await flushPromises();
        expect(vi.mocked(importVetoes).mock.lastCall?.[1]).toEqual([
            { name: "veto_0.json", text: "late", accept_late: true },
        ]);
        expect(outcomes()).toEqual(["veto_0.json: 1 exercise newly contested"]);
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
            marks: [],
            contest_until: null,
            results: [result({ name: "", outcome: "nothing_new" })],
        });
        await wrapper.get("[data-import-pasted]").trigger("click");
        await flushPromises();
        expect(outcomes()).toEqual(["Pasted text: nothing new, imported already"]);
        expect(wrapper.find("textarea").exists()).toBe(false);
    });

    it("makes room for the list once something is contested", async () => {
        const compact = (): string | undefined =>
            wrapper.get("[data-drop-area]").attributes("data-compact");
        await show([]);
        expect(compact()).toBe("false");
        wrapper.unmount();
        await show([item(1, 1)]);
        expect(compact()).toBe("true");
    });

    it("takes an exercise off the list after asking, but none graded again", async () => {
        await show([item(1, 1), item(2, 1, { state: "regraded" })]);
        expect(wrapper.find("[data-remove='2']").exists()).toBe(false);
        vi.mocked(removeVeto).mockResolvedValue({ items: [], marks: [], contest_until: null });
        await wrapper.get("[data-remove='1']").trigger("click");
        await flushPromises();
        expect(removeVeto).not.toHaveBeenCalled();
        const buttons = [...document.querySelectorAll<HTMLElement>("[role=dialog] button")];
        buttons.find((b) => b.textContent.includes("Take off the list"))?.click();
        await flushPromises();
        expect(removeVeto).toHaveBeenCalledExactlyOnceWith(1);
        expect(wrapper.findAll("[data-contested]")).toHaveLength(0);
    });

    it("folds the list once the exam is final", async () => {
        vi.mocked(fetchFinal).mockResolvedValue(FINAL);
        await show([item(1, 1)], "final");
        expect(wrapper.find("[data-drop-area]").exists()).toBe(false);
        expect(wrapper.find("[data-contested]").exists()).toBe(false);
        expect(text(wrapper.get("[data-fold]"))).toBe("1 contested exercise");
        await wrapper.get("[data-fold]").trigger("click");
        expect(wrapper.findAll("[data-contested]")).toHaveLength(1);
        expect(wrapper.find("[data-remove]").exists()).toBe(false);
    });

    it("grades one after the other, with an answer to the student", async () => {
        const items = [item(1, 1), item(2, 2)];
        await show(items);
        Element.prototype.scrollIntoView = vi.fn(); // jsdom has none
        vi.mocked(fetchVeto).mockImplementation((id) => Promise.resolve(answer(id)));
        await wrapper.get("[data-start]").trigger("click");
        await flushPromises();
        expect(panel("[data-student-reason]").textContent).toContain("Look at line 1");

        const points = panel("[data-own-criterion=c1] input") as HTMLInputElement;
        expect(points.value).toBe("");
        type(points, "3");
        points.dispatchEvent(new Event("blur"));
        await save();
        expect(regradeVeto).not.toHaveBeenCalled(); // no answer yet
        expect(document.body.textContent).toContain("Please write a short answer.");

        const done = { ...items[0], state: "regraded" } as VetoItem;
        vi.mocked(regradeVeto).mockResolvedValue({
            items: [done, item(2, 2)],
            marks: [],
            contest_until: null,
        });
        const reply = panel("[data-own-feedback]");
        type(reply.querySelector("textarea") ?? (reply as HTMLTextAreaElement), "You're right.");
        await save();
        expect(regradeVeto).toHaveBeenCalledExactlyOnceWith(1, {
            breakdown: { c1: { points: 3, comment: "" } },
            feedback: "You're right.",
        });
        expect(fetchVeto).toHaveBeenLastCalledWith(2);
        expect(panel("[data-student-reason]").textContent).toContain("Look at line 2");
    });

    it("shows the old points once all are graded again, after asking", async () => {
        await show([item(1, 1, { state: "regraded" })]);
        expect(wrapper.find("[data-start]").exists()).toBe(false);
        vi.mocked(compareVetoes).mockResolvedValue({
            items: [item(1, 1, { state: "compared", points: { before: 2.5, after: 3.5 } })],
            marks: [{ copy_id: 101, copy_number: 1, mark: { before: 4.5, after: 4.75 } }],
            contest_until: null,
        });
        await wrapper.get("[data-compare]").trigger("click");
        await flushPromises();
        expect(compareVetoes).not.toHaveBeenCalled();
        const buttons = [...document.querySelectorAll<HTMLElement>("[role=dialog] button")];
        buttons.find((b) => b.textContent.includes("Compare"))?.click();
        await flushPromises();
        expect(text(wrapper.get("[data-change]"))).toBe("2.5 → 3.5 / 4");
        expect(text(wrapper.get("[data-mark='101']"))).toBe("Copy 14.50→4.75");
        expect(wrapper.find("[data-regrade]").exists()).toBe(false);
        expect(wrapper.find("[data-compare]").exists()).toBe(false);
    });

    it("finishes the exam only once every new result counts", async () => {
        await show([item(1, 1), item(2, 2, { state: "regraded" })]);
        const button = (): HTMLButtonElement =>
            wrapper.get<HTMLButtonElement>("[data-finish]").element;
        expect(button().disabled).toBe(true);
        expect(wrapper.findAll("[data-missing]").map(text)).toEqual([
            "1 contested answer isn't graded again yet",
        ]);
        wrapper.unmount();

        await show([item(1, 1, { state: "regraded" })], "released", [], "2999-01-15");
        expect(button().disabled).toBe(true);
        expect(text(wrapper.get("[data-missing]"))).toContain("Compare the new points");
        expect(text(wrapper.get("[data-hint]"))).toBe(
            "Students can still contest until 15.01.2999",
        );
        wrapper.unmount();

        await show([], "released", [], "2020-01-15");
        expect(wrapper.find("[data-hint]").exists()).toBe(false);
        button().click();
        await flushPromises();
        expect(finishExam).not.toHaveBeenCalled();
        await sayYes("Finish");
        expect(finishExam).toHaveBeenCalledExactlyOnceWith(3);
        expect(moved).toHaveBeenCalledOnce();
    });

    it("shows everyone's final result with names, to copy into a spreadsheet", async () => {
        const writeText = vi.fn().mockResolvedValue(undefined);
        vi.stubGlobal("navigator", { clipboard: { writeText }, userAgent: "" });
        vi.mocked(fetchFinal).mockResolvedValue(FINAL);
        await show([item(1, 2, { state: "compared" })], "final");
        expect(wrapper.findAll("[data-final-row] th").map(text)).toEqual([
            "Berg Kim",
            "Muster Anna",
            "Zeller Kim",
        ]);
        expect(wrapper.findAll("[data-sent]")).toHaveLength(1);
        expect(wrapper.find("[data-finish]").exists()).toBe(false);

        for (const column of ["points", "mark"]) {
            await wrapper.get(`[data-copy=${column}]`).trigger("click");
        }
        expect(writeText.mock.calls).toEqual([["2.5\n\n2.5"], ["4.13\n\n4.13"]]);
        vi.unstubAllGlobals();
    });

    it("opens a finished exam again, naming who has a final report", async () => {
        vi.mocked(fetchFinal).mockResolvedValue(FINAL);
        vi.mocked(reopenExam).mockResolvedValue({ copies: [], absent: [] });
        await show([], "final");
        await wrapper.get("[data-reopen]").trigger("click");
        await flushPromises();
        expect(document.querySelector("[role=dialog]")?.textContent).toContain(
            "Sent already to: Zeller Kim.",
        );
        await sayYes("Open again");
        expect(reopenExam).toHaveBeenCalledExactlyOnceWith(3);
        expect(moved).toHaveBeenCalledOnce();
    });
});
