import UApp from "@nuxt/ui/components/App.vue";
import UDropdownMenu from "@nuxt/ui/components/DropdownMenu.vue";
import USelect from "@nuxt/ui/components/Select.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, type Component } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import { ApiError } from "@/api/errors";
import type { Exam } from "@/api/exams";
import { fetchLateStudents } from "@/api/lateExams";
import {
    fetchMatching,
    matchCopies,
    readNames,
    setAbsent,
    setCopyAside,
    setVariant,
    type CopyMatch,
    type Matching,
    type ReaderStatus,
    type StudentMatch,
} from "@/api/matching";
import StudentPicker from "@/components/StudentPicker.vue";
import { useConfirm } from "@/composables/useConfirm";
import { i18n } from "@/i18n";

import StudentsPanel from "./StudentsPanel.vue";

vi.mock("@/api/matching", async (original) => ({
    ...(await original<typeof import("@/api/matching")>()),
    fetchMatching: vi.fn(),
    matchCopies: vi.fn(),
    readNames: vi.fn(),
    setAbsent: vi.fn(),
    setCopyAside: vi.fn(),
    setVariant: vi.fn(),
}));
vi.mock("@/api/lateExams");
vi.mock("@/composables/useConfirm", () => ({ useConfirm: vi.fn() }));
const confirm = vi.fn<(options: { title: string; description: string }) => Promise<boolean>>();
vi.mocked(useConfirm).mockReturnValue(confirm);

const EXAM = {
    id: 5,
    status: "ingest",
    archived_at: null,
    course: {
        id: 1,
        term: "2026/27",
        school_class: { id: 1, name: "INF23a", archived_at: null },
        module: { id: 1, code: "m319", name: null, archived_at: null },
    },
    forms: [{ id: 2, kind: "class", label: null }],
} as unknown as Exam;

function copy(
    id: number,
    number: number,
    studentId: number | null = null,
    read: Partial<CopyMatch> = {},
): CopyMatch {
    return {
        id,
        number,
        form_id: 2,
        student_id: studentId,
        page_ids: [id * 10, id * 10 + 1],
        own_regions: 0,
        graded: false,
        released: false,
        name_url: `/api/copies/${String(id)}/name-box?v=abc`,
        read_as: null,
        by_reader: false,
        suggestion: null,
        ...read,
    };
}

function student(id: number, last: string, copyId: number | null = null): StudentMatch {
    return { id, last_name: last, first_name: "Kim", left: false, copy_id: copyId, absent: false };
}

/** Copy 2 is Keller's; copies 1 and 3 have no student yet; Müller has no copy. */
const IDLE: ReaderStatus = { state: "idle", done: 0, total: 0, error: null };

const MATCHING: Matching = {
    name_box: true,
    reader: IDLE,
    copies: [copy(10, 1), copy(11, 2, 7), copy(12, 3)],
    students: [student(7, "Keller", 11), student(8, "Müller")],
};

let wrapper: VueWrapper | undefined;

async function mountPanel(exam: Exam = EXAM): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(StudentsPanel, { exam }))),
        {
            global: {
                plugins: [
                    i18n,
                    ui,
                    createRouter({
                        history: createMemoryHistory(),
                        routes: [{ path: "/:any(.*)*", component: { render: () => null } }],
                    }),
                ],
            },
            attachTo: document.body,
        },
    );
    await flushPromises();
    return wrapper;
}

/** Cmd+Z, with nothing focused. */
/** The backend's refusal: copy 10 has AI grades. */
function gradedCopy10(): ApiError {
    return new ApiError("copies_graded", [10]);
}

async function pressUndo(): Promise<void> {
    (document.activeElement as HTMLElement | null)?.blur();
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "z", metaKey: true }));
    await flushPromises();
}

function row(panel: VueWrapper, copyId: number): ReturnType<VueWrapper["get"]> {
    return panel.get(`[data-copy="${String(copyId)}"]`);
}

describe("StudentsPanel", () => {
    beforeEach(() => {
        i18n.global.locale.value = "en";
        localStorage.clear();
        vi.mocked(fetchMatching).mockResolvedValue(MATCHING);
        vi.mocked(readNames).mockResolvedValue(IDLE);
        vi.mocked(fetchLateStudents).mockResolvedValue([]);
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("shows every copy with its name box, and the students without a copy", async () => {
        const panel = await mountPanel();

        expect(panel.get("[data-summary]").text()).toContain("1 of 3 copies have a student");
        expect(panel.get("[data-summary]").text()).toContain("1 student without a copy");
        expect(panel.find("[data-unaccounted]").exists()).toBe(false); // copies still open
        expect(row(panel, 10).text()).toContain("Copy 1");
        expect(row(panel, 10).get("[data-name]").attributes("src")).toBe(
            "/api/copies/10/name-box?v=abc",
        );
        expect(panel.find("[data-student='8']").text()).toContain("Müller Kim");
        expect(panel.find("[data-student='7']").exists()).toBe(false);
        expect(panel.text()).not.toContain("No name box yet");
    });

    it("saves a pick, notes a student moved away, and goes on to the next copy without one", async () => {
        const panel = await mountPanel();
        vi.mocked(matchCopies).mockResolvedValue([{ student_id: 7, from_copy: 11, to_copy: 10 }]);
        vi.mocked(fetchMatching).mockResolvedValue({
            ...MATCHING,
            copies: [copy(10, 1, 7), copy(11, 2), copy(12, 3)],
            students: [student(7, "Keller", 10), student(8, "Müller")],
        });

        panel.findAllComponents(StudentPicker)[0]?.vm.$emit("pick", 7);
        await flushPromises();

        expect(matchCopies).toHaveBeenCalledWith(5, [{ copy_id: 10, student_id: 7 }]);
        expect(row(panel, 11).get("[data-moved]").text()).toBe("Keller Kim moved to copy 1");
        const next: Element | null = document.activeElement;
        expect(next?.closest("[data-copy]")?.getAttribute("data-copy")).toBe("11");
    });

    it("undoes the last pick with Cmd+Z, giving the student back to the copy they came from", async () => {
        const panel = await mountPanel();
        vi.mocked(matchCopies).mockResolvedValue([{ student_id: 7, from_copy: 11, to_copy: 10 }]);
        panel.findAllComponents(StudentPicker)[0]?.vm.$emit("pick", 7);
        await flushPromises();

        (document.activeElement as HTMLElement | null)?.blur();
        window.dispatchEvent(new KeyboardEvent("keydown", { key: "z", metaKey: true }));
        await flushPromises();

        expect(vi.mocked(matchCopies).mock.calls[1]).toEqual([
            5,
            [
                { copy_id: 10, student_id: null },
                { copy_id: 11, student_id: 7 },
            ],
        ]);
    });

    it("asks before a new variant drops the copy's own regions; Cmd+Z undoes only what was done", async () => {
        const exam = {
            ...EXAM,
            forms: [
                { id: 2, kind: "variant", label: "A" },
                { id: 3, kind: "variant", label: "B" },
            ],
        } as unknown as Exam;
        vi.mocked(fetchMatching).mockResolvedValue({
            ...MATCHING,
            copies: [copy(10, 1, null, { own_regions: 2 }), copy(11, 2, 7)],
        });
        const panel = await mountPanel(exam);
        const variantOfFirst = (): VueWrapper =>
            panel.findAllComponents(USelect as Component)[0] as VueWrapper;
        confirm.mockResolvedValue(true);

        // Asked, confirmed, but refused by then: nothing to undo.
        vi.mocked(setVariant)
            .mockRejectedValueOnce(new ApiError("copy_has_own_regions", [1, 2]))
            .mockRejectedValueOnce(new ApiError("exam_locked"));
        variantOfFirst().vm.$emit("update:modelValue", 3);
        await flushPromises();
        expect(confirm).toHaveBeenCalledOnce();
        expect(vi.mocked(setVariant).mock.calls).toEqual([
            [10, 3, false, false],
            [10, 3, true, false],
        ]);
        await pressUndo();
        expect(setVariant).toHaveBeenCalledTimes(2);

        // Asked, confirmed and done: Cmd+Z goes back to variant A.
        vi.mocked(setVariant)
            .mockRejectedValueOnce(new ApiError("copy_has_own_regions", [1, 2]))
            .mockResolvedValue(undefined);
        variantOfFirst().vm.$emit("update:modelValue", 3);
        await flushPromises();
        await pressUndo();
        expect(vi.mocked(setVariant).mock.calls.at(-1)).toEqual([10, 2, true]);
    });

    it("asks before a new variant deletes a graded copy's AI grades", async () => {
        const exam = {
            ...EXAM,
            forms: [
                { id: 2, kind: "variant", label: "A" },
                { id: 3, kind: "variant", label: "B" },
            ],
        } as unknown as Exam;
        vi.mocked(fetchMatching).mockResolvedValue({
            ...MATCHING,
            copies: [copy(10, 1, null, { graded: true }), copy(11, 2, 7)],
        });
        const panel = await mountPanel(exam);
        expect(row(panel, 10).find("[data-graded]").exists()).toBe(true);
        expect(row(panel, 11).find("[data-graded]").exists()).toBe(false);
        const variantOfFirst = (): VueWrapper =>
            panel.findAllComponents(USelect as Component)[0] as VueWrapper;

        // Kept: nothing changes.
        confirm.mockResolvedValueOnce(false);
        vi.mocked(setVariant).mockRejectedValueOnce(gradedCopy10());
        variantOfFirst().vm.$emit("update:modelValue", 3);
        await flushPromises();
        expect(confirm.mock.calls[0]?.[0].title).toBe("Delete the AI grades of copy 1?");
        expect(vi.mocked(setVariant).mock.calls).toEqual([[10, 3, false, false]]);

        // Deleted: sent again, saying so.
        confirm.mockResolvedValueOnce(true);
        vi.mocked(setVariant)
            .mockRejectedValueOnce(gradedCopy10())
            .mockResolvedValueOnce(undefined);
        variantOfFirst().vm.$emit("update:modelValue", 3);
        await flushPromises();
        expect(vi.mocked(setVariant).mock.calls.slice(1)).toEqual([
            [10, 3, false, false],
            [10, 3, false, true],
        ]);
    });

    it("asks before setting a graded copy aside", async () => {
        vi.mocked(fetchMatching).mockResolvedValue({
            ...MATCHING,
            copies: [copy(10, 1, null, { graded: true }), copy(11, 2, 7)],
        });
        vi.mocked(setCopyAside).mockResolvedValue({
            page_ids: [100, 101],
            form_id: 2,
            student_id: null,
        });
        const panel = await mountPanel();
        const notAStudentsCopy = (copyId: number): (() => void) => {
            const menus = panel.findAllComponents(UDropdownMenu as Component);
            const index: number = [10, 11].indexOf(copyId);
            const props = menus[index]?.vm.$props as
                | { items: { label: string; onSelect?: () => void }[][] }
                | undefined;
            const items = props?.items ?? [];
            const item = items.flat().find((i) => i.label === "Not a student's copy");
            return () => item?.onSelect?.();
        };

        confirm.mockResolvedValueOnce(false);
        notAStudentsCopy(10)();
        await flushPromises();
        expect(confirm).toHaveBeenCalledOnce();
        expect(setCopyAside).not.toHaveBeenCalled();

        confirm.mockResolvedValueOnce(true);
        notAStudentsCopy(10)();
        await flushPromises();
        expect(setCopyAside).toHaveBeenCalledWith(10, true);

        notAStudentsCopy(11)(); // not graded: no question
        await flushPromises();
        expect(confirm).toHaveBeenCalledTimes(2);
        expect(setCopyAside).toHaveBeenLastCalledWith(11, false);
    });

    it("marks a student without a copy as absent", async () => {
        const panel = await mountPanel();
        vi.mocked(setAbsent).mockResolvedValue();

        await panel.get("[data-student='8'] button[role='switch']").trigger("click");
        await flushPromises();

        expect(setAbsent).toHaveBeenCalledWith(5, 8, true);
    });

    it("offers a late exam below, and then shows who writes it later", async () => {
        vi.mocked(fetchLateStudents).mockResolvedValue([
            { id: 8, last_name: "Müller", first_name: "Kim", absent: true, late_form_id: 2 },
        ]);
        const panel = await mountPanel({
            ...EXAM,
            forms: [{ id: 2, kind: "class", label: null, in_preparation: false }],
        } as unknown as Exam);

        expect(panel.find("[data-late-exam]").exists()).toBe(true);
        expect(panel.get("[data-late-form='2']").text()).toContain("Later: Müller Kim");
        // "Absent" would lose the plan: that ends with its own ×.
        const absent = panel.get("[data-student='8'] button[role='switch']");
        expect(absent.attributes("disabled")).toBeDefined();
    });

    it("asks for the name box while there is none", async () => {
        vi.mocked(fetchMatching).mockResolvedValue({ ...MATCHING, name_box: false });
        const panel = await mountPanel();

        expect(panel.text()).toContain("No name box yet");
        expect(panel.text()).toContain("Draw it on Regions");
    });

    it("warns about students without a copy once every copy has its student", async () => {
        vi.mocked(fetchMatching).mockResolvedValue({
            ...MATCHING,
            copies: [copy(10, 1, 9), copy(11, 2, 7)],
            students: [
                student(7, "Keller", 11),
                student(8, "Müller"),
                student(9, "Ärni", 10),
                { ...student(6, "Huber"), absent: true },
            ],
        });
        const panel = await mountPanel();

        const warning = panel.get("[data-unaccounted]");
        expect(warning.text()).toContain("1 student without a copy");
        expect(warning.text()).toContain("Müller Kim");
        expect(panel.get("[data-summary]").text()).toContain("1 absent");
    });

    it("asks the reader to read what isn't read yet, and follows it while it reads", async () => {
        vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
        const reading: Matching = {
            ...MATCHING,
            reader: { state: "reading", done: 1, total: 3, error: null },
        };
        // Shown at once, then again once the reader was asked: both while it reads.
        vi.mocked(fetchMatching).mockResolvedValueOnce(reading).mockResolvedValueOnce(reading);
        const panel = await mountPanel();

        expect(readNames).toHaveBeenCalledWith(5, false);
        expect(panel.get("[data-reader]").text()).toContain("Reading the names … 1 / 3");
        expect(fetchMatching).toHaveBeenCalledTimes(2);
        await vi.advanceTimersByTimeAsync(1000);
        await flushPromises();
        expect(fetchMatching).toHaveBeenCalledTimes(3);
        expect(panel.find("[data-reader]").exists()).toBe(false); // done: no more asking
        expect(panel.findComponent(StudentsPanel).emitted("changed")).toBeDefined(); // tick
        await vi.advanceTimersByTimeAsync(3000);
        expect(fetchMatching).toHaveBeenCalledTimes(3);
        vi.useRealTimers();
    });

    it("shows what the reader filled in, and takes its suggestion with Enter", async () => {
        vi.mocked(fetchMatching).mockResolvedValue({
            ...MATCHING,
            copies: [
                copy(10, 1, null, {
                    read_as: "Mul1er",
                    suggestion: { student_id: 8, sure: false },
                }),
                copy(11, 2, 7, { read_as: "Keller Kim", by_reader: true }),
                copy(12, 3),
            ],
        });
        vi.mocked(matchCopies).mockResolvedValue([]);
        const panel = await mountPanel();

        expect(row(panel, 11).find("[data-read]").exists()).toBe(false); // not a line any more:
        expect(row(panel, 11).get("[data-read-by]").attributes("aria-label")).toBe(
            "Read by TRACE as \u201cKeller Kim\u201d", // the sparkle's tooltip
        );
        expect(row(panel, 10).find("[data-read-by]").exists()).toBe(false);
        const input = row(panel, 10).get("input");
        expect(input.attributes("placeholder")).toBe("Suggested: Müller Kim");
        expect(row(panel, 10).get("[data-read]").text()).toContain("Read as \u201cMul1er\u201d");
        expect(row(panel, 12).find("[data-read]").exists()).toBe(false);

        await input.trigger("keydown", { key: "Enter" });
        await flushPromises();

        expect(matchCopies).toHaveBeenCalledWith(5, [{ copy_id: 10, student_id: 8 }]);
    });

    it("offers to try again when the reader couldn't be downloaded", async () => {
        vi.mocked(fetchMatching).mockResolvedValue({
            ...MATCHING,
            reader: { state: "failed", done: 0, total: 0, error: "No internet" },
        });
        const panel = await mountPanel();

        const failed = panel.get("[data-reader-failed]");
        expect(failed.text()).toContain("No internet. Pick the students by hand");
        await failed.get("button").trigger("click");
        await flushPromises();

        expect(readNames).toHaveBeenLastCalledWith(5, true);
    });
});
