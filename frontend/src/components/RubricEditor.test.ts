import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it } from "vitest";
import { defineComponent, h, nextTick } from "vue";

import { i18n } from "@/i18n";
import type { Rubric, RubricProblem } from "@/rubric";

import RubricEditor from "./RubricEditor.vue";

let wrapper: VueWrapper | undefined;

afterEach(() => {
    wrapper?.unmount();
    wrapper = undefined;
});

function rubric(): Rubric {
    return {
        criteria: [
            { id: "k1", description: "Schleife", max_points: 2, levels: [] },
            { id: "k2", description: "", max_points: 1, levels: [] },
        ],
        accepted_alternatives: [],
        common_mistakes: [],
        follow_on_errors: "",
        notes: "",
        clarification: "",
    };
}

function mountEditor(model: Rubric, problems: RubricProblem[] = []): VueWrapper {
    i18n.global.locale.value = "en";
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(RubricEditor, { modelValue: model, maxPoints: 4, pointStep: 0.5, problems }),
                ),
        ),
        { global: { plugins: [i18n, ui] } },
    );
    return wrapper;
}

function button(found: VueWrapper, label: string): HTMLButtonElement {
    const match = found.findAll("button").find((b) => b.text() === label);
    if (!match) {
        throw new Error(`No button "${label}"`);
    }
    return match.element;
}

describe("RubricEditor", () => {
    it("adds a criterion with the next ID and the points still left", async () => {
        const model: Rubric = rubric();
        const editor: VueWrapper = mountEditor(model);
        button(editor, "Criterion").click();
        await nextTick();
        expect(model.criteria[2]).toEqual({ id: "k3", description: "", max_points: 1, levels: [] });
    });

    it("counts the distributed points and lists the problems", () => {
        const editor: VueWrapper = mountEditor(rubric(), [
            { code: "criterion_without_description", criterion: "k2", criterion_index: 1 },
            { code: "points_dont_add_up", points: 3 },
        ]);
        expect(editor.text()).toContain("3 of 4 points distributed");
        expect(editor.text()).toContain("Criterion 2: describe what earns the points.");
        expect(editor.text()).toContain("The criteria add up to 3 of 4 points.");
    });

    it("marks the criterion with a problem", () => {
        const editor: VueWrapper = mountEditor(rubric(), [
            { code: "criterion_without_description", criterion: "k2", criterion_index: 1 },
        ]);
        const cards = editor.findAll("[data-criterion]");
        expect(cards[0]?.classes()).not.toContain("border-error/60");
        expect(cards[1]?.classes()).toContain("border-error/60");
    });

    it("says when the rubric is ready", () => {
        const editor: VueWrapper = mountEditor(rubric());
        expect(editor.text()).toContain("ready to confirm");
    });
});
