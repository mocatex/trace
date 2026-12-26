import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import type { Exam } from "@/api/exams";
import {
    fetchMatching,
    matchCopies,
    setAbsent,
    type CopyMatch,
    type Matching,
    type StudentMatch,
} from "@/api/matching";
import StudentPicker from "@/components/StudentPicker.vue";
import { i18n } from "@/i18n";

import StudentsPanel from "./StudentsPanel.vue";

vi.mock("@/api/matching", async (original) => ({
    ...(await original<typeof import("@/api/matching")>()),
    fetchMatching: vi.fn(),
    matchCopies: vi.fn(),
    setAbsent: vi.fn(),
}));

const EXAM = {
    id: 5,
    status: "ingest",
    course: {
        id: 1,
        term: "2026/27",
        school_class: { id: 1, name: "INF23a", archived_at: null },
        module: { id: 1, code: "m319", name: null, archived_at: null },
    },
    forms: [{ id: 2, kind: "class", label: null }],
} as unknown as Exam;

function copy(id: number, number: number, studentId: number | null = null): CopyMatch {
    return {
        id,
        number,
        form_id: 2,
        student_id: studentId,
        page_ids: [id * 10, id * 10 + 1],
        own_regions: 0,
        name_url: `/api/copies/${String(id)}/name-box?v=abc`,
    };
}

function student(id: number, last: string, copyId: number | null = null): StudentMatch {
    return { id, last_name: last, first_name: "Kim", left: false, copy_id: copyId, absent: false };
}

/** Copy 2 is Keller's; copies 1 and 3 have no student yet; Müller has no copy. */
const MATCHING: Matching = {
    name_box: true,
    copies: [copy(10, 1), copy(11, 2, 7), copy(12, 3)],
    students: [student(7, "Keller", 11), student(8, "Müller")],
};

let wrapper: VueWrapper | undefined;

async function mountPanel(): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(StudentsPanel, { exam: EXAM }))),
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

function row(panel: VueWrapper, copyId: number): ReturnType<VueWrapper["get"]> {
    return panel.get(`[data-copy="${String(copyId)}"]`);
}

describe("StudentsPanel", () => {
    beforeEach(() => {
        i18n.global.locale.value = "en";
        localStorage.clear();
        vi.mocked(fetchMatching).mockResolvedValue(MATCHING);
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

    it("marks a student without a copy as absent", async () => {
        const panel = await mountPanel();
        vi.mocked(setAbsent).mockResolvedValue();

        await panel.get("[data-student='8'] button[role='switch']").trigger("click");
        await flushPromises();

        expect(setAbsent).toHaveBeenCalledWith(5, 8, true);
    });

    it("asks for the name box while there is none", async () => {
        vi.mocked(fetchMatching).mockResolvedValue({ ...MATCHING, name_box: false });
        const panel = await mountPanel();

        expect(panel.text()).toContain("No name box yet");
        expect(panel.text()).toContain("Draw it on Regions");
    });
});
