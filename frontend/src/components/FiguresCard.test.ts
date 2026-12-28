import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import type { Exercise } from "@/api/exercises";
import type { Figure } from "@/api/figures";
import { i18n } from "@/i18n";

import FiguresCard from "./FiguresCard.vue";

vi.mock("@/api/figures", async (original) => ({
    ...(await original<typeof import("@/api/figures")>()),
    deleteFigures: vi.fn(),
    replaceFigurePicture: vi.fn(),
}));

function figure(id: number, name: string, placed: boolean): Figure {
    return {
        id,
        name,
        file_name: `${"0".repeat(63)}${String(id)}.png`,
        url: `/api/figure-files/${"0".repeat(63)}${String(id)}.png`,
        media_type: "image/png",
        width: 400,
        height: 200,
        pixel_ratio: 1,
        origin: "upload",
        placed,
        recuttable: false,
        updated_at: "2026-12-23T10:00:00Z",
    };
}

function exercise(figures: Figure[]): Exercise {
    return {
        id: 7,
        form_id: 2,
        exam_id: 1,
        position: 1,
        label: "1",
        title: null,
        task_start: "",
        task: "",
        task_html: "",
        sample_solution: "",
        sample_solution_html: "",
        max_points: 4,
        point_step: 0.5,
        rubric_ready: false,
        has_draft: true,
        rubric_empty: false,
        import_id: null,
        needs_check: false,
        points_by_ai: false,
        ai_draft: null,
        solution_by_ai: false,
        open_note_count: 0,
        open_notes: [],
        rubric_versions: [],
        rubric_problems: [],
        figures,
    };
}

type AddPicture = (file: File, origin: "upload" | "pasted") => Promise<string | undefined>;

let wrapper: VueWrapper | undefined;

function mountCard(
    figures: Figure[],
    addPicture: AddPicture = vi.fn<AddPicture>(),
    changeable = true,
): VueWrapper {
    i18n.global.locale.value = "en";
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(FiguresCard, {
                        exercise: exercise(figures),
                        changeable,
                        canInsert: false,
                        addPicture,
                    }),
                ),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    return wrapper;
}

beforeEach(() => {
    localStorage.clear(); // unfolded, as on a first visit
});

afterEach(() => {
    wrapper?.unmount();
    wrapper = undefined;
    vi.clearAllMocks();
});

/** Folds or unfolds the card the way you do: a click on its title. */
async function toggle(card: VueWrapper): Promise<void> {
    await card.get("[data-figures-toggle]").trigger("click");
    await flushPromises();
}

describe("FiguresCard", () => {
    it("starts unfolded; folded, its title still says how many and how many aren't placed", async () => {
        const card = mountCard([figure(1, "erd", true), figure(2, "fig-1", false)]);
        const title = card.get("[data-figures-toggle]");
        expect(title.attributes("aria-expanded")).toBe("true");
        expect(card.findAll("[data-figure]")).toHaveLength(2);

        await toggle(card);
        expect(title.attributes("aria-expanded")).toBe("false");
        expect(title.text()).toContain("2");
        expect(title.text()).toContain("1 not placed");
        expect(card.findAll("[data-figure]")).toHaveLength(0);
        expect(localStorage.getItem("trace-figures-unfolded")).toBe("false"); // for the next one
    });

    it("shows each figure with its name and marks the unplaced ones", () => {
        const card = mountCard([figure(1, "erd", true), figure(2, "fig-1", false)]);
        const tiles = card.findAll("[data-figure]");
        expect(tiles.map((tile) => tile.attributes("data-figure"))).toEqual(["erd", "fig-1"]);
        expect(tiles[0]?.text()).toContain("placed in a text");
        expect(tiles[1]?.text()).toContain("not placed");
    });

    it("explains how to add figures while there are none", () => {
        const card = mountCard([]);
        expect(card.text()).toContain("No figures yet:");
    });

    it("offers nothing to add once the exam is locked", () => {
        const card = mountCard([], vi.fn<AddPicture>(), false);
        expect(card.text()).toContain("No figures");
        expect(card.text()).not.toContain("add, drop or paste");
        expect(card.findAll("button").filter((b) => b.text() === "Add figure")).toEqual([]);
    });

    it("adds dropped pictures one after the other", async () => {
        const order: string[] = [];
        const addPicture = vi.fn<AddPicture>((file) => {
            order.push(file.name);
            return Promise.resolve(file.name);
        });
        const card = mountCard([], addPicture);
        const files = [
            new File(["a"], "a.png", { type: "image/png" }),
            new File(["b"], "b.png", { type: "image/png" }),
        ];
        const drop = new Event("drop", { bubbles: true, cancelable: true });
        Object.defineProperty(drop, "dataTransfer", { value: { types: ["Files"], files } });
        card.get("section").element.dispatchEvent(drop);
        await flushPromises();
        expect(order).toEqual(["a.png", "b.png"]);
        expect(addPicture).toHaveBeenCalledWith(files[0], "upload");
        expect(drop.defaultPrevented).toBe(true);
        expect(card.get("[data-figures-toggle]").attributes("aria-expanded")).toBe("true");
    });
});
