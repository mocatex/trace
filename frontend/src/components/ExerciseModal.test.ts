import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { DOMWrapper, flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import { ApiError } from "@/api/errors";
import { createExercise, editExercise, suggestExerciseLabel, type Exercise } from "@/api/exercises";
import { i18n } from "@/i18n";

import ExerciseModal from "./ExerciseModal.vue";

// No real requests: each test decides what the backend "answers"; `inputOf` stays real.
vi.mock("@/api/exercises", async (original) => ({
    ...(await original<typeof import("@/api/exercises")>()),
    createExercise: vi.fn(),
    editExercise: vi.fn(),
    suggestExerciseLabel: vi.fn(),
}));

const existing: Exercise = {
    id: 5,
    form_id: 2,
    exam_id: 1,
    position: 1,
    label: "2a",
    title: "Schleifen",
    task_start: "Schreibe eine Schleife.",
    task: "Schreibe eine Schleife.",
    task_html: "<p>Schreibe eine Schleife.</p>\n",
    sample_solution: "for …",
    sample_solution_html: "<p>for …</p>\n",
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
    open_notes: [],
    rubric_versions: [],
    rubric_problems: [],
    figures: [],
};

let wrapper: VueWrapper | undefined;

async function openDialog(props: Record<string, unknown>): Promise<void> {
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(ExerciseModal, { formId: 2, pointStep: 0.5, open: true, ...props }),
                ),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
}

/** The dialog is teleported to the end of the page, so it's searched there. */
function field(index: number): HTMLInputElement {
    const inputs = document.querySelectorAll<HTMLInputElement>("[role=dialog] input");
    const found: HTMLInputElement | undefined = inputs[index];
    if (!found) {
        throw new Error(`no input ${String(index)}`);
    }
    return found;
}

async function type(input: HTMLInputElement, text: string): Promise<void> {
    input.value = text;
    input.dispatchEvent(new Event("input"));
    await flushPromises();
}

function button(label: string): DOMWrapper<HTMLButtonElement> {
    const found = [...document.querySelectorAll("button")].find(
        (b) => b.textContent.trim() === label,
    );
    if (!found) {
        throw new Error(`no button "${label}"`);
    }
    return new DOMWrapper(found);
}

beforeEach(() => {
    vi.mocked(suggestExerciseLabel).mockResolvedValue("3");
    vi.mocked(createExercise).mockResolvedValue(existing);
    vi.mocked(editExercise).mockResolvedValue(existing);
});

afterEach(() => {
    wrapper?.unmount();
    vi.clearAllMocks();
});

describe("ExerciseModal", () => {
    it("suggests the next number and creates the exercise with empty texts", async () => {
        await openDialog({});
        expect(field(0).value).toBe("3");
        await type(field(1), "  Arrays ");
        await type(field(2), "6");
        await button("Create").trigger("click");
        await flushPromises();
        expect(createExercise).toHaveBeenCalledWith(2, {
            label: "3",
            title: "Arrays",
            max_points: 6,
            point_step: 0.5,
            task: "",
            sample_solution: "",
        });
    });

    it("needs points before it can create", async () => {
        await openDialog({});
        expect(button("Create").element.disabled).toBe(true);
    });

    it("changes an exercise and keeps its texts", async () => {
        await openDialog({ exercise: existing });
        expect(suggestExerciseLabel).not.toHaveBeenCalled();
        await type(field(1), "");
        await button("Save").trigger("click");
        await flushPromises();
        expect(editExercise).toHaveBeenCalledWith(5, {
            label: "2a",
            title: null,
            task: "Schreibe eine Schleife.",
            max_points: 4,
            point_step: 0.5,
            sample_solution: "for …",
        });
    });

    it("shows why the backend refused", async () => {
        vi.mocked(createExercise).mockRejectedValue(new ApiError("exercise_label_taken"));
        await openDialog({});
        await type(field(2), "2");
        await button("Create").trigger("click");
        await flushPromises();
        expect(document.querySelector("[role=dialog]")?.textContent).toContain(
            "already has an exercise with this label",
        );
    });
});
