import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import { fetchExerciseAnswers, type AnswerResult, type ExerciseAnswers } from "@/api/grading";
import { i18n } from "@/i18n";
import { showNames } from "@/results";

import ResultGrid from "./ResultGrid.vue";

vi.mock("@/api/grading");

function answer(copy: number, changes: Partial<AnswerResult> = {}): AnswerResult {
    return {
        sheet_id: copy * 10,
        copy_id: copy,
        copy_number: copy,
        pseudonym: `K7M2-Q9X${String(copy)}`,
        student: { id: copy, last_name: "Keller", first_name: `Ben${String(copy)}` },
        state: "graded",
        points: 3,
        flags: [],
        warnings: [],
        own: false,
        vetoed: false,
        example: false,
        released: false,
        parts: [
            {
                page: 1,
                on_copy: true,
                picture_url: `/p/${String(copy)}`,
                grid_url: `/g/${String(copy)}`,
                frame: null,
            },
        ],
        ...changes,
    };
}

let wrapper: VueWrapper | undefined;
let opened: [number, number[]][] = [];

async function mountGrid(changes: Partial<ExerciseAnswers> = {}): Promise<void> {
    vi.mocked(fetchExerciseAnswers).mockResolvedValue({
        exercise_id: 5,
        label: "2",
        title: "Methode mit Bedingung",
        max_points: 4,
        answers: [
            answer(1),
            answer(2, { state: "failed", points: null }),
            answer(3, {
                points: 2.5,
                flags: [{ type: "unreadable", reason: "", region_hint: "" }],
            }),
            answer(4, { state: "blank", points: 0 }),
        ],
        cohort: "too_few",
        observations: [],
        ...changes,
    });
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(ResultGrid, {
                        exerciseId: 5,
                        version: "1",
                        onOpen: (id: number, order: number[]) => opened.push([id, order]),
                    }),
                ),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
}

function cards(): HTMLElement[] {
    return [...document.querySelectorAll<HTMLElement>("[data-answer]")];
}

function shownWhose(): (string | undefined)[] {
    return cards().map((c) => c.querySelector("[data-whose]")?.textContent);
}

describe("ResultGrid", () => {
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        showNames.value = false;
        opened = [];
    });

    it("shows each answer with its points, those needing a look first", async () => {
        await mountGrid();
        expect(cards().map((c) => c.querySelector("[data-points]")?.textContent.trim())).toEqual([
            "By hand",
            "2.5 / 4",
            "3 / 4",
            "0 / 4",
        ]);
        expect(cards()[0]?.querySelector("img")?.getAttribute("src")).toBe("/g/2");
    });

    it("hides the names until asked, then shows them", async () => {
        await mountGrid();
        expect(shownWhose()[0]).toBe("K7M2-Q9X2");
        showNames.value = true;
        await flushPromises();
        expect(shownWhose()[0]).toBe("Keller Ben2");
    });

    it("opens an answer with the order shown, for the arrows", async () => {
        await mountGrid();
        cards()[1]?.querySelector<HTMLButtonElement>("[data-open]")?.click();
        expect(opened).toEqual([[30, [20, 30, 10, 40]]]);
    });

    it("shows what the cohort pass found, marks the answers a warning names, opens them", async () => {
        const warning = {
            id: 9,
            type: "consistency",
            description: "Same mistake, 1 and 3 points.",
            pseudonyms: ["K7M2-Q9X1", "K7M2-Q9X4"],
            acknowledged_at: null,
        };
        await mountGrid({
            cohort: "done",
            observations: [warning],
            answers: [answer(4, { state: "blank", points: 0 }), answer(1, { warnings: [9] })],
        });
        const found = document.querySelector("[data-observations]");
        expect(found?.textContent).toContain("Same mistake, 1 and 3 points.");
        expect(found?.querySelector("[data-out-of-date]")).toBeNull();
        // The warned answer needs a look: first, and marked.
        expect(cards().map((c) => c.dataset.answer)).toEqual(["10", "40"]);
        expect(cards()[0]?.querySelector("[data-consistency]")?.textContent).toContain(
            "Check consistency",
        );
        expect(cards()[1]?.querySelector("[data-consistency]")).toBeNull();
        document.querySelectorAll<HTMLButtonElement>("[data-named]")[1]?.click();
        expect(opened).toEqual([[40, [10, 40]]]);
    });

    it("keeps an older pass's findings visible, marked out of date; says when there are too few", async () => {
        const mistake = {
            id: 3,
            type: "common_mistake",
            description: "Many forget the unit.",
            pseudonyms: [],
            acknowledged_at: null,
        };
        await mountGrid({ cohort: "waiting", observations: [mistake] });
        expect(document.querySelector("[data-out-of-date]")).not.toBeNull();
        wrapper?.unmount();
        document.body.innerHTML = "";
        await mountGrid();
        expect(document.querySelector("[data-observations]")).toBeNull();
        expect(document.querySelector("[data-cohort-too-few]")).not.toBeNull();
        wrapper?.unmount();
        document.body.innerHTML = "";
        await mountGrid({ cohort: "done", observations: [] }); // nothing found: nothing shown
        expect(document.querySelector("[data-observations]")).toBeNull();
        expect(document.querySelector("[data-cohort-too-few]")).toBeNull();
    });

    it("shows own points, also where the AI gave none", async () => {
        await mountGrid({ answers: [answer(2, { state: "failed", points: 2, own: true })] });

        expect(cards()[0]?.textContent).toContain("2 / 4");
        expect(cards()[0]?.textContent).not.toContain("By hand");
    });
});
