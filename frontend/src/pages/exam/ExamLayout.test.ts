import UApp from "@nuxt/ui/components/App.vue";
import UDashboardGroup from "@nuxt/ui/components/DashboardGroup.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter, RouterView, type Router } from "vue-router";

import { fetchExam, startScans, type Exam } from "@/api/exams";
import { backToReleased } from "@/api/pseudonymization";
import { i18n } from "@/i18n";

import ExamLayout from "./ExamLayout.vue";
import ExercisesStep from "./ExercisesStep.vue";
import ScansStep from "./ScansStep.vue";

vi.mock("@/api/exams"); // no real requests: the test decides what the backend "answers"
vi.mock("@/api/marks");
vi.mock("@/api/pseudonymization");

/** A class exam in setup with one exercise whose rubric is still a draft. */
function exam(changes: Partial<Exam> = {}): Exam {
    return {
        id: 5,
        title: "Test 3",
        exam_date: "2027-01-20",
        language: "de",
        is_evaluation: false,
        released: false,
        exam_code: "M319-INF23A-03",
        mode: "class",
        status: "setup",
        settings: {
            review_sample_percent: 5,
            show_sample_solution: false,
            cohort_pass: true,
            calibration: false,
            point_step: 0.5,
            address: "sie",
        },
        grade_scale: { kind: "swiss", points_for_top_mark: null },
        copied_from: null,
        archived_at: null,
        course: {
            id: 1,
            term: "2026/27",
            school_class: { id: 1, name: "INF23a", archived_at: null },
            module: { id: 1, code: "m319", name: null, archived_at: null },
        },
        forms: [
            {
                id: 9,
                kind: "class",
                label: null,
                marker_code: "M319-INF23A-03",
                added_late: false,
                in_preparation: false,
                released: false,
                total: 4,
                exercises: [],
            },
        ],
        exercise_count: 1,
        empty_forms: 0,
        open_rubrics: 1,
        totals_differ: false,
        review_done: false,
        progress: {
            copies: 0,
            uploads_not_ready: 0,
            exercises_without_region: 1,
            forms_without_name_box: 1,
            copies_without_student: 0,
            copies_without_variant: 0,
            students_missing: 0,
            absent: 0,
            copies_released: 0,
            reports_to_send: 0,
        },
        ...changes,
    };
}

let router: Router;
let wrapper: VueWrapper | undefined;

/** The exam pages as in the app: the layout with a page per step below it. */
async function open(path: string): Promise<VueWrapper> {
    router = createRouter({
        history: createMemoryHistory(),
        routes: [
            {
                path: "/exams/:id(\\d+)",
                component: ExamLayout,
                props: (route) => ({ id: Number(route.params.id) }),
                children: [
                    { path: "exercises", component: ExercisesStep, meta: { step: "exercises" } },
                    { path: "scans", component: ScansStep, meta: { step: "scans" } },
                    { path: "reports", component: { template: "<p/>" }, meta: { step: "reports" } },
                    { path: "grading", component: { template: "<p/>" }, meta: { step: "grading" } },
                ],
            },
        ],
    });
    await router.push(path);
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(UDashboardGroup, () => h(RouterView)))),
        { global: { plugins: [i18n, ui, router] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

/** The step bar's steps: name, and whether it's done (✓), current (●) or later (○). */
function stepBar(page: VueWrapper): string[] {
    return page.findAll("nav[aria-label='Steps of the exam'] li").map((li) => {
        const marks: Record<string, string> = { done: "✓", current: "●", later: "○" };
        return `${marks[li.attributes("data-state") ?? ""] ?? "?"} ${li.get("a").text()}`;
    });
}

describe("ExamLayout", () => {
    beforeAll(async () => {
        await import("@nuxt/ui/components/Toast.vue"); // loaded on first use otherwise
    });
    afterEach(() => {
        wrapper?.unmount();
        vi.clearAllMocks();
        document.body.innerHTML = "";
    });

    it("opens an exam at its current step and shows where it stands", async () => {
        vi.mocked(fetchExam).mockResolvedValue(exam({ status: "ingest" }));
        const page = await open("/exams/5");

        expect(router.currentRoute.value.path).toBe("/exams/5/scans");
        expect(stepBar(page)).toEqual([
            "✓ Exercises",
            "● Scans",
            "○ Regions",
            "○ Students",
            "○ Grading",
            "○ Review",
            "○ Reports",
            "○ Contested",
        ]);
        expect(page.get("[aria-current=step]").text()).toBe("Scans");
        expect(page.text()).toContain("Back to setup");
        expect(page.text()).not.toContain("Continue here"); // it's the page shown
    });

    it("on another step's page, fills that step and says where the work goes on", async () => {
        vi.mocked(fetchExam).mockResolvedValue(exam({ status: "ingest" }));
        const page = await open("/exams/5/exercises");

        const shown = page.get("[aria-current=step]");
        expect(shown.text()).toBe("Exercises");
        expect(shown.get("span").classes()).toContain("bg-primary");
        const goesOn = page.findAll("li").filter((li) => li.text().includes("Continue here"));
        expect(goesOn.map((li) => li.get("a").text())).toEqual(["Scans"]);
        expect(goesOn[0]?.get("a > span").classes()).not.toContain("bg-primary");
    });

    it("starts the scans: drafts are fine, the step bar follows at once", async () => {
        vi.mocked(fetchExam).mockResolvedValueOnce(exam());
        const page = await open("/exams/5/scans");
        expect(page.text()).toContain("1 rubric not confirmed yet: needed before grading");
        const start = page.findAll("button").find((b) => b.text() === "Start scans");
        expect(start?.attributes("disabled")).toBeUndefined();

        vi.mocked(startScans).mockResolvedValue(exam({ status: "ingest" }));
        vi.mocked(fetchExam).mockResolvedValue(exam({ status: "ingest" }));
        await start?.trigger("click");
        await flushPromises();

        expect(startScans).toHaveBeenCalledWith(5);
        expect(stepBar(page).slice(0, 2)).toEqual(["✓ Exercises", "● Scans"]);
        expect(page.text()).toContain("Back to setup");
    });

    it("can't start the scans while a variant has no exercises", async () => {
        vi.mocked(fetchExam).mockResolvedValue(exam({ empty_forms: 1 }));
        const page = await open("/exams/5/scans");

        expect(page.text()).toContain("1 variant has no exercises");
        const start = page.findAll("button").find((b) => b.text() === "Start scans");
        expect(start?.attributes("disabled")).toBeDefined();
    });

    it("shows where the exam stands first, next to its source; the course is in the header", async () => {
        vi.mocked(fetchExam).mockResolvedValue(
            exam({
                status: "ingest",
                copied_from: { id: 2, title: "Schlussprüfung", exam_code: "M319-INF21A-01" },
            }),
        );
        const page = await open("/exams/5/exercises");

        const cards = page.get(".grid.gap-3").element.children;
        // textContent runs the card's lines together: "title" + "line below".
        expect([...cards].map((card) => card.textContent.replace(/\s+/g, " ").trim())).toEqual([
            "The scans have startedBefore grading: 1 rubric not confirmed",
            "Copied from:SchlussprüfungM319-INF21A-01",
        ]);
        expect(cards[0]?.getAttribute("href")).toBe("/exams/5/scans");
        expect(page.get("[data-exam-code]").text()).toBe("M319-INF23A-03");
        expect(page.get("[data-course-link]").attributes("href")).toBe("/courses/1");
        expect(page.get("[data-course-link]").text().replace(/\s+/g, " ")).toBe("m319 · INF23a");
        // Exercises and variants are fixed once the scans started: no buttons to add them.
        const adders = page
            .findAll("button")
            .filter((b) => /Add variant|New exercise|Import with AI/.test(b.text()));
        expect(adders).toEqual([]);
    });

    it("says in the line below the title that it's an evaluation exam", async () => {
        vi.mocked(fetchExam).mockResolvedValue(exam({ is_evaluation: true }));
        const page = await open("/exams/5/exercises");
        expect(page.get("[data-evaluation]").text()).toBe("· Evaluation");
    });

    it("says what's fixed while a late exam is on its way, and lets it be called off", async () => {
        const back: Exam = exam({ status: "ingest" });
        const forms = back.forms.map((form) => ({ ...form, released: true }));
        const progress = { ...back.progress, copies: 3, copies_released: 3 };
        vi.mocked(fetchExam).mockResolvedValue({ ...back, forms, progress });
        const page = await open("/exams/5/exercises");
        expect(page.get("[data-late-release]").text()).toContain("The reports are out");
        expect(page.get("[data-read-only]").text()).toContain("the reports on this version");

        vi.mocked(fetchExam).mockResolvedValue({ ...back, forms, progress, status: "released" });
        await page.get("[data-call-off]").trigger("click");
        await flushPromises();
        expect(backToReleased).toHaveBeenCalledExactlyOnceWith(5);
        expect(router.currentRoute.value.path).toBe("/exams/5/reports");
        expect(page.find("[data-late-release]").exists()).toBe(false);
    });

    it("says in one slim line that a graded exam can't change", async () => {
        vi.mocked(fetchExam).mockResolvedValue(exam({ status: "review" }));
        const page = await open("/exams/5/exercises");
        expect(page.get("[data-read-only]").text()).toBe("Read-only: grading has started.");
    });
});
