import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { DOMWrapper, flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import {
    applyNote,
    dismissNote,
    fetchExercise,
    reopenNote,
    type Exercise,
    type ExerciseNote,
} from "@/api/exercises";
import { renderMarkdown } from "@/api/markdown";
import { i18n } from "@/i18n";

import ExerciseNotes from "./ExerciseNotes.vue";

vi.mock("@/api/exercises", async (original) => ({
    ...(await original<typeof import("@/api/exercises")>()),
    applyNote: vi.fn(),
    dismissNote: vi.fn(),
    fetchExercise: vi.fn(),
    reopenNote: vi.fn(),
}));
vi.mock("@/api/markdown", () => ({ renderMarkdown: vi.fn() }));

const SOLUTION_NOTE: ExerciseNote = {
    id: 5,
    about: "solution",
    text: "The loop stops at 99: the sum is 4950.",
    text_html: "<p>The loop stops at 99: the sum is 4950.</p>",
    suggested_solution: "for (int i = 1; i <= 100; i++)",
    suggested_rubric: null,
    suggested_task: null,
};
const TASK_NOTE: ExerciseNote = {
    id: 6,
    about: "task",
    text: "The task names no language.",
    text_html: "<p>The task names no language.</p>",
    suggested_solution: null,
    suggested_rubric: null,
    suggested_task: null,
};

const TASK_FIX: ExerciseNote = {
    ...TASK_NOTE,
    id: 8,
    suggested_task: "Write it in Java.",
};

function exercise(notes: ExerciseNote[]): Exercise {
    return {
        id: 7,
        sample_solution_html: "<p>i &lt; 100</p>",
        task_html: "<p>Write it.</p>",
        rubric_versions: [],
        open_notes: notes,
    } as unknown as Exercise;
}

let wrapper: VueWrapper | undefined;
const changed = vi.fn();

async function mountNotes(notes: ExerciseNote[]): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(ExerciseNotes, {
                        exercise: exercise(notes),
                        changeable: true,
                        onChanged: changed,
                    }),
                ),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

function button(label: string, within: ParentNode = document): DOMWrapper<HTMLButtonElement> {
    const found = [...within.querySelectorAll("button")].find(
        (b) => b.textContent.trim() === label,
    );
    if (!found) {
        throw new Error(`no button "${label}"`);
    }
    return new DOMWrapper(found);
}

describe("ExerciseNotes", () => {
    beforeEach(() => {
        i18n.global.locale.value = "en";
        vi.mocked(fetchExercise).mockResolvedValue(exercise([]));
        vi.mocked(renderMarkdown).mockResolvedValue("<p>i &lt;= 100</p>");
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("shows nothing without open notes", async () => {
        await mountNotes([]);
        expect(document.querySelector("[data-exercise-notes]")).toBeNull();
    });

    it("applies a fix, and Undo takes it back", async () => {
        await mountNotes([SOLUTION_NOTE, TASK_NOTE]);
        expect(document.querySelectorAll("[data-apply]")).toHaveLength(1); // the task note has none

        await new DOMWrapper(document.querySelector("[data-apply]")).trigger("click");
        await flushPromises();
        expect(applyNote).toHaveBeenCalledWith(5);
        expect(changed).toHaveBeenCalledWith(exercise([]));

        await new Promise((resolve) => setTimeout(resolve, 100)); // the toast shows a moment later
        const undo = [...document.querySelectorAll("button")].find((b) =>
            b.textContent.includes("Undo"),
        );
        undo?.click();
        await new Promise((resolve) => setTimeout(resolve, 100));
        await flushPromises();
        expect(reopenNote).toHaveBeenCalledWith(5);
    });

    it("shows a reworded task beside the task now", async () => {
        vi.mocked(renderMarkdown).mockResolvedValue("<p>Write it in Java.</p>");
        await mountNotes([TASK_FIX]);
        await button("Show fix").trigger("click");
        await flushPromises();

        expect(document.querySelector("[data-suggested]")?.textContent).toContain(
            "Write it in Java.",
        );
        expect(document.body.textContent).toContain("Write it.");
        expect(renderMarkdown).toHaveBeenCalledWith("Write it in Java.", 7);
    });

    it("dismisses a note", async () => {
        await mountNotes([TASK_NOTE]);
        await button("Dismiss").trigger("click");
        await flushPromises();
        expect(dismissNote).toHaveBeenCalledWith(6);
    });

    it("shows the fix beside the solution now, and applies it from there", async () => {
        await mountNotes([SOLUTION_NOTE]);
        await button("Show fix").trigger("click");
        await flushPromises();

        const suggested = document.querySelector("[data-suggested]");
        expect(suggested?.textContent).toContain("i <= 100");
        expect(document.body.textContent).toContain("i < 100");
        expect(renderMarkdown).toHaveBeenCalledWith(SOLUTION_NOTE.suggested_solution, 7);

        const dialog = document.querySelector("[role='dialog']") ?? document;
        await button("Apply", dialog).trigger("click");
        await flushPromises();
        expect(applyNote).toHaveBeenCalledWith(5);
    });
});
