import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";

import { fetchExercise, type Exercise } from "@/api/exercises";
import { i18n } from "@/i18n";

import ExerciseAside from "./ExerciseAside.vue";

vi.mock("@/api/exercises");

const rubric = (clarification: string): object => ({
    criteria: [],
    accepted_alternatives: [],
    common_mistakes: [],
    follow_on_errors: "",
    notes: "",
    clarification,
});

describe("ExerciseAside", () => {
    it("shows the task, the sample solution and the confirmed rubric; loads the next exercise", async () => {
        vi.mocked(fetchExercise).mockImplementation((id) =>
            Promise.resolve({
                task_html: `<p>Task ${String(id)}</p>`,
                sample_solution_html: id === 1 ? "<p>while (true)</p>" : "",
                rubric_versions: [
                    { version: 1, confirmed_at: "2026-12-01", rubric: rubric("Any loop") },
                    { version: 2, confirmed_at: null, rubric: rubric("Not confirmed") },
                ],
            } as Exercise),
        );
        const wrapper = mount(ExerciseAside, {
            props: { exerciseId: 1 },
            global: { plugins: [i18n, ui] },
        });
        await flushPromises();
        expect(wrapper.text()).toContain("Task 1");
        expect(wrapper.find("[data-sample-solution]").text()).toContain("while (true)");

        await wrapper.find("[data-aside-rubric] button").trigger("click");
        expect(wrapper.find("[data-clarification]").text()).toContain("Any loop");

        await wrapper.setProps({ exerciseId: 2 });
        await flushPromises();
        expect(wrapper.text()).toContain("Task 2");
        expect(wrapper.find("[data-sample-solution]").text()).toContain("no sample solution");
    });
});
