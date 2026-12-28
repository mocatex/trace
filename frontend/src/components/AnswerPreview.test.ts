import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import { fetchAnswerSheets, setBlank, type AnswerSheet } from "@/api/answerSheets";
import type { ExerciseSummary } from "@/api/exams";
import { i18n } from "@/i18n";

import AnswerPreview from "./AnswerPreview.vue";

vi.mock("@/api/answerSheets");
const fetched = vi.mocked(fetchAnswerSheets);
const saved = vi.mocked(setBlank);

function exercise(id: number, label: string, title: string): ExerciseSummary {
    return {
        id,
        position: id,
        label,
        title,
        task_start: "",
        max_points: 4,
        point_step: 0.5,
        rubric_ready: true,
        has_draft: false,
        rubric_empty: false,
        import_id: null,
        needs_check: false,
        points_by_ai: false,
        ai_draft: null,
        solution_by_ai: false,
        open_note_count: 0,
    };
}

const EXERCISES: ExerciseSummary[] = [
    exercise(10, "1", "Variablen"),
    exercise(11, "2", "Methode"),
    { ...exercise(12, "3", ""), title: null, task_start: "Berechne mit einer Schleife" },
];
const COLORS = new Map([
    [10, "#0284c7"],
    [11, "#7c3aed"],
    [12, "#d97706"],
]);

function part(page: number, url: string | null): AnswerSheet["parts"][number] {
    return {
        page,
        on_copy: url !== null,
        picture_url: url,
        grid_url: url === null ? null : `${url}&size=grid`,
        frame: null,
    };
}

function sheet(id: number, exerciseId: number, parts: AnswerSheet["parts"]): AnswerSheet {
    return {
        id,
        exercise_id: exerciseId,
        pseudonym: `K7M${String(id)}-Q9XD`,
        content_type: "image",
        is_blank: false,
        blank_by_teacher: false,
        ink: 31.2,
        parts,
    };
}

let wrapper: VueWrapper | undefined;

afterEach(() => {
    wrapper?.unmount();
    wrapper = undefined;
    fetched.mockReset();
    saved.mockReset();
});

async function open(copyId: number | null): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(AnswerPreview, {
                        copyId,
                        exercises: EXERCISES,
                        colors: COLORS,
                        editable: true,
                    }),
                ),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

describe("AnswerPreview", () => {
    it("shows each answer with its pseudonym, cut as the AI gets it", async () => {
        fetched.mockResolvedValue([
            // The backend lists them in the form's order; a missing one shows as "no region".
            sheet(2, 10, [part(1, "/api/answer-sheets/2/parts/1"), part(4, null)]),
            sheet(3, 11, [part(2, "/api/answer-sheets/3/parts/1")]),
            sheet(4, 12, []),
        ]);
        const view: VueWrapper = await open(5);

        expect(fetched).toHaveBeenCalledWith(5);
        const answers = view.findAll("[data-answer]");
        expect(answers.map((a) => a.find("header").text())).toEqual([
            "1VariablenK7M2-Q9XD",
            "2MethodeK7M3-Q9XD",
            "3Berechne mit einer SchleifeK7M4-Q9XD", // no title: the task's start
        ]);
        const [first, second, third] = answers;
        expect(first?.findAll("img").map((img) => img.attributes("src"))).toEqual([
            "/api/answer-sheets/2/parts/1",
        ]);
        expect(first?.text()).toContain("Part 1 · page 1");
        expect(first?.text()).toContain("This copy has no page 4");
        expect(second?.text()).not.toContain("Part 1"); // one part: no caption
        expect(second?.find("img").attributes("alt")).toBe("Exercise 2, part 1, as the AI gets it");
        expect(third?.text()).toContain("No region yet");
    });

    it("says why a copy of unknown variant has no answers yet", async () => {
        const view: VueWrapper = await open(null);

        expect(fetched).not.toHaveBeenCalled();
        expect(view.text()).toContain("This copy's variant isn't known yet");
        expect(view.findAll("[data-answer]")).toHaveLength(0);
    });

    it("shows a blank answer dimmed, and marks an answer blank with its badge", async () => {
        const blank: AnswerSheet = { ...sheet(2, 10, [part(1, "/p/2")]), is_blank: true, ink: 0.2 };
        fetched.mockResolvedValue([blank, sheet(3, 11, [part(2, "/p/3")])]);
        const view: VueWrapper = await open(5);

        const [first, second] = view.findAll("[data-answer]");
        expect(first?.find("[data-blank]").text()).toBe("Blank");
        expect(first?.find("img").classes()).toContain("opacity-50");
        expect(second?.find("[data-blank]").exists()).toBe(false);

        saved.mockResolvedValue({ ...blank, is_blank: false, blank_by_teacher: true });
        await first?.find("[data-blank]").trigger("click");
        await flushPromises();

        expect(saved).toHaveBeenCalledWith(2, false);
        expect(first?.find("[data-blank]").text()).toBe("Not blank (you)");
        expect(first?.find("img").classes()).not.toContain("opacity-50");
    });
});
