import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import type { Exam } from "@/api/exams";
import {
    confirmPseudonymization,
    fetchCutProblems,
    fetchSamples,
    type Sample,
} from "@/api/pseudonymization";
import AiSamples from "@/components/AiSamples.vue";
import { i18n } from "@/i18n";

import GatePanel from "./GatePanel.vue";

vi.mock("@/api/pseudonymization", async (original) => ({
    ...(await original<typeof import("@/api/pseudonymization")>()),
    confirmPseudonymization: vi.fn(),
    fetchCutProblems: vi.fn(),
    fetchSamples: vi.fn(),
}));

const PROGRESS = {
    copies: 3,
    uploads_not_ready: 0,
    exercises_without_region: 0,
    forms_without_name_box: 0,
    copies_without_student: 0,
    copies_without_variant: 0,
    students_missing: 0,
    absent: 0,
    copies_released: 0,
    reports_to_send: 0,
};

function exam(progress: Partial<typeof PROGRESS> = {}, openRubrics = 0): Exam {
    return {
        id: 5,
        status: "ingest",
        archived_at: null,
        course: {
            school_class: { archived_at: null },
            module: { archived_at: null },
        },
        forms: [
            {
                id: 2,
                label: null,
                exercises: [
                    { id: 31, label: "1", title: "Variablen", task_start: "" },
                    { id: 33, label: "3", title: "Schleifen", task_start: "" },
                ],
            },
        ],
        open_rubrics: openRubrics,
        totals_differ: false,
        progress: { ...PROGRESS, ...progress },
    } as unknown as Exam;
}

function sample(exerciseId: number, pseudonym: string): Sample {
    return {
        copy_id: 10,
        copy_number: 2,
        answer: {
            id: exerciseId * 10,
            exercise_id: exerciseId,
            pseudonym,
            content_type: "image",
            parts: [
                {
                    page: 1,
                    on_copy: true,
                    picture_url: `/api/answer-sheets/${String(exerciseId)}/parts/1?v=a`,
                    grid_url: null,
                    frame: null,
                },
            ],
            is_blank: false,
            blank_by_teacher: false,
            ink: 12,
        },
    };
}

let wrapper: VueWrapper | undefined;

async function mountPanel(of: Exam): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(GatePanel, { exam: of }))),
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

function confirmButton(panel: VueWrapper): ReturnType<VueWrapper["get"]> {
    return panel.get("[data-confirm-pseudonymization]");
}

describe("GatePanel", () => {
    beforeEach(() => {
        i18n.global.locale.value = "en";
        vi.mocked(fetchCutProblems).mockResolvedValue([]);
        vi.mocked(fetchSamples).mockResolvedValue([
            sample(31, "K7M2-Q9XD"),
            sample(33, "P4RT-W8ZC"),
        ]);
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("says what is still missing, with a link to fix it, and keeps Confirm off", async () => {
        const panel = await mountPanel(exam({ copies_without_student: 2 }, 1));

        const open = panel.get("[data-check='studentsOpen']");
        expect(open.attributes("data-ok")).toBe("false");
        expect(open.text()).toContain("2 copies have no student yet");
        expect(open.get("a").attributes("href")).toBe("/exams/5/students");
        expect(panel.get("[data-check='rubricsOpen']").text()).toContain(
            "1 rubric isn't confirmed",
        );
        expect(panel.get("[data-check='nameBox']").attributes("data-ok")).toBe("true");
        expect(confirmButton(panel).attributes("disabled")).toBeDefined();
        expect(panel.text()).toContain("Possible once everything above is ready");
    });

    it("confirms after the dialog says what is sent and what stays", async () => {
        vi.mocked(confirmPseudonymization).mockResolvedValue(exam());
        const panel = await mountPanel(exam());

        await confirmButton(panel).trigger("click");
        await flushPromises();
        const dialog = document.body.querySelector("[data-pseudonymization-modal]");
        expect(dialog?.textContent).toContain("Sent to the AI");
        expect(dialog?.textContent).toContain("Which pseudonym belongs to whom");
        document.body.querySelector<HTMLButtonElement>("[data-confirm]")?.click();
        await flushPromises();

        expect(confirmPseudonymization).toHaveBeenCalledWith(5);
        expect(panel.findComponent(GatePanel).emitted("changed")).toHaveLength(1);
    });

    it("confirms nothing when the dialog is cancelled", async () => {
        const panel = await mountPanel(exam());

        await confirmButton(panel).trigger("click");
        await flushPromises();
        const cancel = [...document.body.querySelectorAll("button")].find(
            (b) => b.textContent.trim() === "Cancel",
        );
        cancel?.click();
        await flushPromises();

        expect(confirmPseudonymization).not.toHaveBeenCalled();
        expect(panel.findComponent(GatePanel).emitted("changed")).toBeUndefined();
    });

    it("warns about answers that don't reach the AI as drawn, with a link to the check", async () => {
        vi.mocked(fetchCutProblems).mockResolvedValue([
            {
                copy_id: 10,
                copy_number: 1,
                form_id: 2,
                missing: [{ exercise_id: 33, page: 3 }],
                extra_pages: [],
            },
            { copy_id: 13, copy_number: 4, form_id: 2, missing: [], extra_pages: [4] },
        ]);
        const panel = await mountPanel(exam());

        const warnings = panel.get("[data-cut-warnings]");
        expect(warnings.text()).toContain(
            "Copy 1: exercise 3 is on page 3, which this copy doesn't have.",
        );
        expect(warnings.text()).toContain("Copy 4: page 4 has no answer region");
        expect(warnings.findAll("a").map((a) => a.attributes("href"))).toEqual([
            "/exams/5/regions?check=33",
            "/exams/5/regions?check=31",
        ]);
        expect(confirmButton(panel).attributes("disabled")).toBeUndefined(); // only warnings
    });

    it("shows one answer per exercise as the AI gets it, and picks others on request", async () => {
        const panel = await mountPanel(exam());

        const samples = panel.findAll("[data-sample]");
        expect(samples).toHaveLength(2);
        expect(samples[0]?.text()).toContain("Variablen");
        expect(samples[0]?.get("[data-pseudonym]").text()).toBe("K7M2-Q9XD");
        expect(samples[0]?.get("img").attributes("src")).toBe("/api/answer-sheets/31/parts/1?v=a");
        expect(samples[1]?.get("a").attributes("href")).toBe("/exams/5/regions?check=33");

        await panel.get("[data-other-samples]").trigger("click");
        await flushPromises();
        expect(fetchSamples).toHaveBeenCalledTimes(2);
    });

    it("after the confirmation the samples start folded, and load once opened", async () => {
        wrapper = mount(
            defineComponent(
                () => () => h(UApp, () => h(AiSamples, { exam: exam(), foldable: true })),
            ),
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
        const toggle = wrapper.get("[data-samples-toggle]");
        expect(toggle.attributes("aria-expanded")).toBe("false");
        expect(fetchSamples).not.toHaveBeenCalled();
        expect(wrapper.findAll("[data-sample]")).toHaveLength(0);

        await toggle.trigger("click");
        await flushPromises();
        expect(fetchSamples).toHaveBeenCalledTimes(1);
        expect(wrapper.findAll("[data-sample]")).toHaveLength(2);
    });
});
