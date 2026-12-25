import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, ref } from "vue";

import { fetchCheck, type CopyAnswer, type ExerciseCheck } from "@/api/answerSheets";
import type { ExerciseSummary } from "@/api/exams";
import { i18n } from "@/i18n";

import AnswerGrid from "./AnswerGrid.vue";

vi.mock("@/api/answerSheets");
const fetched = vi.mocked(fetchCheck);

function exercise(id: number, label: string): ExerciseSummary {
    return {
        id,
        position: id,
        label,
        title: `Aufgabe ${label}`,
        task_start: "",
        max_points: 4,
        point_step: 0.5,
        rubric_ready: true,
        has_draft: false,
    };
}

const EXERCISES: ExerciseSummary[] = [exercise(10, "1"), exercise(11, "2")];
const COLORS = new Map([
    [10, "#0284c7"],
    [11, "#7c3aed"],
]);
// Copies 7, 8 and 9 of the exam are the 1st, 2nd and 3rd.
const NUMBERS = new Map([
    [7, 1],
    [8, 2],
    [9, 3],
]);
const FRAME = { x: 0.1, y: 0.05, width: 0.8, height: 0.9 };

function answer(copyId: number, fields: Partial<CopyAnswer> = {}): CopyAnswer {
    const url = `/api/answer-sheets/${String(copyId)}/parts/1?v=abc`;
    return {
        copy_id: copyId,
        sheet_id: copyId * 10,
        parts: [
            {
                page: 1,
                on_copy: true,
                picture_url: url,
                grid_url: `${url}&size=grid`,
                frame: FRAME,
            },
        ],
        own_regions: false,
        page_missing: false,
        ...fields,
    };
}

let wrapper: VueWrapper | undefined;

afterEach(() => {
    wrapper?.unmount();
    wrapper = undefined;
    fetched.mockReset();
    opened.mockReset();
    localStorage.clear();
});

const opened = vi.fn();

async function open(unknown = 0): Promise<VueWrapper> {
    const exerciseId = ref<number>();
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(AnswerGrid, {
                        exercises: EXERCISES,
                        colors: COLORS,
                        numbers: NUMBERS,
                        unknown,
                        exerciseId: exerciseId.value,
                        "onUpdate:exerciseId": (id: number | undefined) => {
                            exerciseId.value = id;
                        },
                        onOpen: opened,
                    }),
                ),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

function check(answers: CopyAnswer[], extra: ExerciseCheck["extra_pages"] = []): ExerciseCheck {
    return { answers, extra_pages: extra };
}

describe("AnswerGrid", () => {
    it("shows one exercise's answer from every copy, a missing page first", async () => {
        fetched.mockResolvedValue(
            check([
                answer(7),
                answer(8, { own_regions: true }),
                answer(9, {
                    parts: [
                        { page: 1, on_copy: false, picture_url: null, grid_url: null, frame: null },
                    ],
                    page_missing: true,
                }),
            ]),
        );
        const view: VueWrapper = await open();

        expect(fetched).toHaveBeenCalledWith(10); // the first exercise
        const cards = view.findAll("[data-copy]");
        expect(cards.map((c) => c.attributes("data-copy"))).toEqual(["9", "7", "8"]);
        expect(cards[0]?.find("[data-page-missing]").text()).toBe("Page 1 missing");
        expect(cards[1]?.find("img").attributes("src")).toBe(
            "/api/answer-sheets/7/parts/1?v=abc&size=grid",
        );
        expect(cards[2]?.text()).toContain("Own regions");
        // The region's frame inside the picture, in the exercise's color.
        const frame = cards[1]?.find("[data-frame]");
        expect(frame?.attributes("style")).toContain("left: 10%");
        expect(frame?.attributes("style")).toContain("width: 80%");
    });

    it("lists extra pages without an answer and opens a copy where it needs fixing", async () => {
        fetched.mockResolvedValue(check([answer(7), answer(8)], [{ copy_id: 8, pages: [4] }]));
        const view: VueWrapper = await open(2);

        const extra = view.find("[data-extra-pages]");
        expect(extra.text()).toContain("Copy 2: page 4 has no answer region");
        expect(view.text()).toContain("2 copies aren't shown: their variant isn't known yet");

        await extra.find("button").trigger("click");
        expect(opened).toHaveBeenLastCalledWith(8, 4);
        await view.find('[data-copy="7"]').trigger("click");
        expect(opened).toHaveBeenLastCalledWith(7, 1);
    });

    it("loads the exercise picked in the tabs", async () => {
        fetched.mockResolvedValue(check([answer(7)]));
        const view: VueWrapper = await open();

        const tab = view.findAll('[role="tab"]').find((t) => t.text() === "2");
        await tab?.trigger("mousedown", { button: 0 });
        await flushPromises();
        expect(fetched).toHaveBeenLastCalledWith(11);
        expect(view.text()).toContain("Exercise 2");
    });
});
