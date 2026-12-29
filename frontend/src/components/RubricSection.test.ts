import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, nextTick, shallowRef } from "vue";

import { saveRubricDraft, type Exercise } from "@/api/exercises";
import { i18n } from "@/i18n";
import type { Rubric, RubricVersion } from "@/rubric";

import RubricSection from "./RubricSection.vue";

// No real requests, and no router: the leave guards aren't part of these tests.
vi.mock("@/api/exercises", async (original) => ({
    ...(await original<typeof import("@/api/exercises")>()),
    saveRubricDraft: vi.fn(),
    confirmRubric: vi.fn(),
    discardRubricDraft: vi.fn(),
}));
vi.mock("vue-router", () => ({ onBeforeRouteLeave: vi.fn(), onBeforeRouteUpdate: vi.fn() }));

const RUBRIC: Rubric = {
    criteria: [{ id: "k1", description: "Schleife", max_points: 4, levels: [] }],
    accepted_alternatives: [],
    common_mistakes: [],
    follow_on_errors: "",
    notes: "",
    clarification: "",
};

function version(number: number, confirmedAt: string | null): RubricVersion {
    return {
        version: number,
        rubric: RUBRIC,
        origin: "structured",
        confirmed_at: confirmedAt,
        updated_at: "2026-12-20T10:00:00Z",
    };
}

function exercise(versions: RubricVersion[]): Exercise {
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
        rubric_ready: versions.some((v) => v.confirmed_at !== null),
        has_draft: versions.some((v) => v.confirmed_at === null),
        rubric_empty: false,
        import_id: null,
        needs_check: false,
        points_by_ai: false,
        ai_draft: null,
        solution_by_ai: false,
        open_note_count: 0,
        open_notes: [],
        rubric_versions: versions,
        rubric_problems: [],
        figures: [],
    };
}

let wrapper: VueWrapper | undefined;
const changed = vi.fn();

function mountSection(of: Exercise): VueWrapper {
    i18n.global.locale.value = "en";
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(RubricSection, { exercise: of, changeable: true, onChanged: changed }),
                ),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    return wrapper;
}

function sentRubric(call: number): Rubric {
    const args = vi.mocked(saveRubricDraft).mock.calls[call];
    if (!args) {
        throw new Error(`No save number ${String(call + 1)}`);
    }
    return args[1];
}

beforeEach(() => {
    // Only the timers of the save delay; flushPromises needs the real setImmediate.
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    vi.mocked(saveRubricDraft).mockImplementation((_id, rubric) =>
        Promise.resolve({
            ...exercise([version(1, null)]),
            rubric_versions: [{ ...version(1, null), rubric }],
        }),
    );
});

afterEach(() => {
    wrapper?.unmount();
    wrapper = undefined;
    vi.useRealTimers();
    vi.clearAllMocks();
});

describe("RubricSection", () => {
    it("saves a draft by itself, once, after the last change", async () => {
        const section: VueWrapper = mountSection(exercise([version(1, null)]));
        const description = section.find("textarea");
        await description.setValue("Schleife von 2");
        await vi.advanceTimersByTimeAsync(300);
        await description.setValue("Schleife von 2 bis 20");
        await vi.advanceTimersByTimeAsync(300);
        expect(saveRubricDraft).not.toHaveBeenCalled(); // still typing

        await vi.advanceTimersByTimeAsync(300);
        await flushPromises();
        expect(saveRubricDraft).toHaveBeenCalledTimes(1);
        expect(sentRubric(0).criteria[0]?.description).toBe("Schleife von 2 bis 20");
        expect(changed).toHaveBeenCalledTimes(1);
        expect(section.text()).toContain("All changes saved");
    });

    it("shows a draft the AI filled meanwhile, without saving it back", async () => {
        i18n.global.locale.value = "en";
        const shown = shallowRef<Exercise>(exercise([version(1, null)]));
        wrapper = mount(
            defineComponent(
                () => () =>
                    h(UApp, () => h(RubricSection, { exercise: shown.value, changeable: true })),
            ),
            { global: { plugins: [i18n, ui] }, attachTo: document.body },
        );
        const filled: Rubric = {
            ...RUBRIC,
            criteria: [{ id: "loop", description: "Von der KI", max_points: 4, levels: [] }],
        };

        shown.value = exercise([{ ...version(1, null), rubric: filled }]);
        await nextTick();
        await vi.advanceTimersByTimeAsync(1000);
        await flushPromises();

        expect(wrapper.find("textarea").element.value).toBe("Von der KI");
        expect(saveRubricDraft).not.toHaveBeenCalled();
    });

    it("shows a confirmed rubric read-only and starts a new version from it", async () => {
        const section: VueWrapper = mountSection(exercise([version(1, "2026-12-20T10:00:00Z")]));
        expect(section.find("textarea").exists()).toBe(false);
        expect(section.text()).toContain("Schleife");

        const start = section.findAll("button").find((b) => b.text() === "Change (new version)");
        await start?.trigger("click");
        await flushPromises();
        expect(saveRubricDraft).toHaveBeenCalledTimes(1);
        expect(sentRubric(0)).toEqual(RUBRIC);
    });
});
