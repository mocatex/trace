import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, ref, shallowRef } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import type { Exam } from "@/api/exams";
import { fetchAnswerDetail, type AnswerResult, type ExerciseAnswers } from "@/api/grading";
import { fetchJob, type Job } from "@/api/jobs";
import {
    approveGrades,
    fetchComparison,
    fetchReview,
    giveFullPoints,
    regradeExercise,
    seeObservation,
    takeBackApprovals,
    takePointsBack,
    type Comparison,
    type Review,
    type ReviewItem,
} from "@/api/review";
import type { Resource } from "@/composables/useResource";
import { i18n } from "@/i18n";
import { showNames } from "@/results";

import { EXAM_KEY } from "./examContext";
import ReviewPanel from "./ReviewPanel.vue";

vi.mock("@/api/grading");
vi.mock("@/api/review");
vi.mock("@/api/exercises");
vi.mock("@/api/lateExams", () => ({ fetchLateStudents: () => Promise.resolve([]) }));
vi.mock("@/api/jobs", { spy: true });

const EXAM = {
    id: 3,
    status: "review",
    archived_at: null,
    course: { school_class: { archived_at: null }, module: { archived_at: null } },
    forms: [{ id: 1, kind: "class", label: null, exercises: [{ id: 5 }] }],
} as unknown as Exam;

function answer(sheet: number, changes: Partial<AnswerResult> = {}): AnswerResult {
    return {
        sheet_id: sheet,
        copy_id: sheet,
        copy_number: sheet,
        pseudonym: `P${String(sheet)}`,
        student: null,
        state: "graded",
        points: 3,
        flags: [],
        warnings: [],
        parts: [],
        own: false,
        vetoed: false,
        example: false,
        released: false,
        ...changes,
    };
}

function observation(seenAt: string | null): ExerciseAnswers["observations"][number] {
    return {
        id: 40,
        type: "misconception",
        description: "Many start at 1",
        pseudonyms: [],
        acknowledged_at: seenAt,
    };
}

function review(
    states: Record<number, ReviewItem["state"]> = {},
    changes: Partial<ExerciseAnswers> = {},
): Review {
    return {
        items: [1, 2, 7, 8].map((id) => ({
            sheet_id: id,
            copy_id: id,
            exercise_id: 5,
            grade_id: id + 100,
            outcome: id > 6 ? "blank" : "graded",
            reason: "flag",
            state: states[id] ?? "open",
        })),
        exercises: [
            {
                exercise_id: 5,
                label: "1",
                title: "Loops",
                max_points: 4,
                answers: [
                    answer(1),
                    answer(2),
                    answer(7, { state: "blank", points: 0 }),
                    answer(8, { state: "blank", points: 0 }),
                ],
                cohort: "done",
                observations: [observation(null)],
                ...changes,
            },
        ],
        regrades: [],
        grading: [],
        copies: [],
        absent: [],
    };
}

/** Answers 1 and 2: the same total, but not on the same criterion. */
const COMPARISON: Comparison = {
    criteria: [
        { id: "k1", description: "Loop", max_points: 2, full: 1, mean: 1.5 },
        { id: "k2", description: "Output", max_points: 2, full: 2, mean: 2 },
    ],
    scored: 2,
    answers: [1, 2].map((id) => ({
        sheet_id: id,
        transcription: `for ${String(id)}`,
        breakdown: [
            { criterion_id: "k1", points: id, comment: `why ${String(id)}` },
            { criterion_id: "k2", points: 2, comment: "" },
        ],
        note: null,
    })),
    clarification: "",
    to_ai: 2,
    compares: false,
};

/** Two observations; the first names both answers, the second only answer 2. */
function twoObservations(...seenIds: number[]): ExerciseAnswers["observations"] {
    const at = (id: number): string | null => (seenIds.includes(id) ? "2026-12-29" : null);
    return [
        { ...observation(at(40)), type: "common_mistake", pseudonyms: ["P1", "P2"] },
        { ...observation(at(41)), id: 41, type: "consistency", pseudonyms: ["P2"] },
    ];
}

function job(changes: Partial<Job>): Job {
    return { id: 9, status: "queued", done: 0, total: 3, error: null, ...changes } as Job;
}

let wrapper: VueWrapper | undefined;

async function mountPanel(found: Review): Promise<void> {
    vi.mocked(fetchReview).mockResolvedValue(found);
    vi.mocked(fetchAnswerDetail).mockReturnValue(new Promise(() => undefined));
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/:all(.*)*", component: { render: () => null } }],
    });
    const shared: Resource<Exam> = {
        data: shallowRef(EXAM),
        error: ref(null),
        loading: ref(false),
        reload: () => Promise.resolve(),
    };
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(ReviewPanel, { exam: EXAM }))),
        {
            global: { plugins: [i18n, ui, router], provide: { [EXAM_KEY as symbol]: shared } },
            attachTo: document.body,
        },
    );
    await flushPromises();
}

async function press(key: string, init: KeyboardEventInit = {}): Promise<void> {
    (document.activeElement ?? document.body).dispatchEvent(
        new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...init }),
    );
    await flushPromises();
}

async function click(selector: string): Promise<void> {
    find(selector)?.click();
    await flushPromises();
}

function write(selector: string, value: string): void {
    const field = document.querySelector<HTMLInputElement | HTMLTextAreaElement>(selector);
    if (!field) {
        throw new Error(`no ${selector}`);
    }
    field.value = value;
    field.dispatchEvent(new Event("input", { bubbles: true }));
}

function find(selector: string): HTMLElement | null {
    return document.querySelector<HTMLElement>(selector);
}

function student(id: number, lastName: string): AnswerResult["student"] {
    return { id, last_name: lastName, first_name: "A" };
}

/** The table's copies, from top to bottom. */
function rows(): (string | undefined)[] {
    return [...document.querySelectorAll<HTMLElement>("[data-row]")].map((r) => r.dataset.row);
}

describe("ReviewPanel", () => {
    beforeEach(() => {
        localStorage.setItem("trace-review-view", "exercise");
        showNames.value = false;
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("leads through the observations, the answers and the blank ones", async () => {
        const seen = { observations: [observation("2026-12-29T10:00:00Z")] };
        await mountPanel(review({ 1: "approved" }));
        expect(find("[data-review-progress]")?.textContent).toContain("1 of 4");
        expect(find("[data-continue]")?.textContent).toContain("3 left");

        find("[data-continue]")?.click();
        await flushPromises();
        expect(find("[data-review-observations]")).not.toBeNull();

        vi.mocked(seeObservation).mockResolvedValue(review({ 1: "approved" }, seen));
        await press("Enter");
        expect(seeObservation).toHaveBeenCalledWith(3, 40, true);
        expect(fetchAnswerDetail).toHaveBeenLastCalledWith(2); // 1 is approved already

        await press("ArrowRight");
        expect(find("[data-review-blank]")).not.toBeNull();
        vi.mocked(approveGrades).mockResolvedValue(
            review({ 1: "approved", 7: "approved", 8: "approved" }, seen),
        );
        await press("Enter");
        expect(approveGrades).toHaveBeenCalledWith(3, [107, 108]);
        expect(fetchAnswerDetail).toHaveBeenLastCalledWith(2); // the only one left

        vi.mocked(takeBackApprovals).mockResolvedValue(review({ 1: "approved" }, seen));
        await press("z");
        expect(takeBackApprovals).toHaveBeenCalledWith(3, [107, 108]);
        expect(find("[data-review-blank]")).not.toBeNull();
    });

    describe("on an observation", () => {
        beforeEach(async () => {
            Element.prototype.scrollIntoView = vi.fn<() => void>(); // jsdom has none
            vi.mocked(fetchComparison).mockResolvedValue(COMPARISON);
            await mountPanel(review({}, { observations: twoObservations() }));
            await click("[data-continue]");
        });
        afterEach(() => {
            Reflect.deleteProperty(Element.prototype, "scrollIntoView");
        });

        it("compares the answers it names, criterion by criterion", async () => {
            expect(fetchComparison).toHaveBeenCalledWith(5);
            expect(find("[data-unfolded='true']")?.dataset.observation).toBe("40");
            expect(document.querySelectorAll("[data-column]")).toHaveLength(2);
            expect(find("[data-criterion='k1']")?.dataset.differs).toBe("true");
            expect(find("[data-criterion='k1']")?.textContent).toContain("why 1");
            expect(find("[data-criterion='k2']")?.dataset.differs).toBe("false");
            expect(find("[data-class='k1']")?.textContent).toContain("1 of 2");

            await click("[data-observation='41'] button");
            expect(find("[data-unfolded='true']")?.dataset.observation).toBe("41");
            expect(document.querySelectorAll("[data-column]")).toHaveLength(1);
        });

        it("goes through them one by one when nothing has to change", async () => {
            vi.mocked(seeObservation).mockResolvedValueOnce(
                review({}, { observations: twoObservations(40) }),
            );
            await press("Enter");
            expect(seeObservation).toHaveBeenLastCalledWith(3, 40, true);
            expect(find("[data-unfolded='true']")?.dataset.observation).toBe("41");

            vi.mocked(seeObservation).mockResolvedValueOnce(
                review({}, { observations: twoObservations(40, 41) }),
            );
            await press("Enter");
            expect(fetchAnswerDetail).toHaveBeenLastCalledWith(1);
        });

        it("gives full points on a criterion, and takes them back", async () => {
            await press("p");
            await press("Enter", { metaKey: true });
            expect(find("[data-points-error]")).not.toBeNull(); // no criterion chosen
            await click("[data-choose='k1']");
            expect(find("[data-gains]")?.textContent).toContain("1 answer");
            write("[data-sentence]", "Any loop counts.");

            vi.mocked(giveFullPoints).mockResolvedValue({ review: review(), own_grade_ids: [77] });
            vi.mocked(seeObservation).mockResolvedValue(
                review({}, { observations: twoObservations(40) }),
            );
            await press("Enter", { metaKey: true });
            expect(giveFullPoints).toHaveBeenCalledWith(5, {
                criteria: ["k1"],
                sheet_ids: null,
                blank: false,
                comment: "Any loop counts.",
                observation_id: 40,
            });
            expect(seeObservation).toHaveBeenLastCalledWith(3, 40, true);
            expect(find("[data-points-form]")).toBeNull();
            expect(find("[data-unfolded='true']")?.dataset.observation).toBe("40");

            vi.mocked(takePointsBack).mockResolvedValue(review());
            await press("z");
            expect(takePointsBack).toHaveBeenCalledWith(3, [77]);
            expect(seeObservation).toHaveBeenLastCalledWith(3, 40, false);
        });

        it("has the exercise graded again with a comment, and tells what changed", async () => {
            const running: Review = {
                ...review({}, { cohort: "to_do" }),
                regrades: [{ exercise_id: 5, job: job({}) }],
                grading: [],
            };
            vi.mocked(regradeExercise).mockResolvedValue(running);
            const answers: ((found: Job) => void)[] = [];
            vi.mocked(fetchJob).mockReturnValue(
                new Promise((resolve) => {
                    answers.push(resolve);
                }),
            );

            await press("g");
            expect(find("[data-regrade-form]")).not.toBeNull();
            write("[data-comment] textarea, textarea[data-comment]", "Any loop counts.");
            await press("Enter", { metaKey: true });
            expect(regradeExercise).toHaveBeenCalledWith(5, {
                comment: "Any loop counts.",
                sheet_ids: null,
            });
            expect(find("[data-review-observations]")).toBeNull(); // nothing else is left
            expect(find("[data-regrade-progress]")?.textContent).toContain("Exercise 1");

            vi.mocked(fetchReview).mockResolvedValue(
                review({}, { answers: [answer(1, { points: 4 }), answer(2, { points: 4 })] }),
            );
            answers[0]?.(job({ status: "done", done: 3 }));
            await flushPromises();
            expect(find("[data-regrade-progress]")).toBeNull();
            expect(document.body.textContent).toContain("More points: 2 · fewer: 0");
        });
    });

    it("comes back to the blank answers from one opened there", async () => {
        await mountPanel(review({ 1: "approved", 2: "approved" }, { observations: [] }));
        find("[data-continue]")?.click();
        await flushPromises();
        find("[data-review-blank] [data-thumb='8']")?.click();
        await flushPromises();
        expect(fetchAnswerDetail).toHaveBeenLastCalledWith(8);

        find("[data-back]")?.click();
        await flushPromises();
        expect(find("[data-review-blank]")).not.toBeNull();
        expect(find("[data-back]")).toBeNull();
    });

    it("has a line for the blank answers, to confirm them and take that back", async () => {
        const confirmed = review({ 7: "approved", 8: "approved" });
        vi.mocked(approveGrades).mockResolvedValue(confirmed);
        await mountPanel(review({ 7: "approved" }));
        expect(find("[data-blank-line]")?.dataset.done).toBe("false");
        await click("[data-blank-line]");
        await click("[data-main='blank']");
        expect(approveGrades).toHaveBeenCalledWith(3, [108]);
        wrapper?.unmount();

        await mountPanel(confirmed); // later: nothing decided in this panel yet
        expect(find("[data-blank-line]")?.dataset.done).toBe("true");
        await click("[data-blank-line]");
        vi.mocked(takeBackApprovals).mockResolvedValue(review());
        await press("z");
        expect(takeBackApprovals).toHaveBeenCalledWith(3, [107, 108]);
        expect(find("[data-review-blank]")).not.toBeNull();
    });

    it("folds an exercise once everything is checked", async () => {
        const answers = { 1: "approved", 2: "approved", 7: "approved", 8: "approved" } as const;
        await mountPanel(review(answers));
        expect(find("[data-observations-line]")?.textContent).toContain("0 of 1 seen");
        wrapper?.unmount();

        await mountPanel(review(answers, { observations: [observation("2026-12-29")] }));
        expect(find("[data-review-answer]")).toBeNull();
        await click("[data-fold='true']");
        expect(document.querySelectorAll("[data-review-answer]")).toHaveLength(2);
    });

    it("says when everything is checked", async () => {
        await mountPanel(
            review(
                { 1: "approved", 2: "overridden", 7: "approved", 8: "approved" },
                { observations: [] },
            ),
        );

        expect(find("[data-review-progress]")?.textContent).toContain("Everything is checked");
        expect(find("[data-continue]")).toBeNull();
    });

    it("points to the grading when a comparison is out of date", async () => {
        await mountPanel(review({}, { cohort: "to_do" }));

        expect(find("[data-out-of-date-note]")).not.toBeNull();
        expect(find("[data-observations-line]")).toBeNull();
    });

    describe("the table", () => {
        const found: Review = {
            ...review(
                { 1: "approved" },
                {
                    answers: [
                        answer(1, { student: student(1, "Weber") }),
                        answer(2, { student: student(2, "Keller"), state: "failed", points: null }),
                    ],
                },
            ),
            copies: [
                { copy_id: 1, points: 3, max_points: 4, missing: 0, mark: 4.5 },
                { copy_id: 2, points: 0, max_points: 4, missing: 1, mark: null },
            ],
            absent: [{ id: 3, last_name: "Meier", first_name: "B" }],
        };
        beforeEach(() => {
            localStorage.setItem("trace-review-view", "table");
        });

        it("shows points, totals and marks, and opens an answer", async () => {
            await mountPanel(found);
            expect(find("[data-review-group]")).toBeNull();
            expect(find("[data-cell='1']")?.dataset.cellState).toBe("approved");
            expect(find("[data-row='1'] [data-mark]")?.textContent.trim()).toBe("4.50");
            expect(find("[data-row='2'] [data-total]")?.textContent).toContain("1 missing");
            expect(find("[data-row='2'] [data-mark]")?.textContent.trim()).toBe("–");

            await click("[data-cell='2']");
            expect(fetchAnswerDetail).toHaveBeenLastCalledWith(2);
        });

        it("names nobody until asked to, then goes by name", async () => {
            await mountPanel(found);
            expect(rows()).toEqual(["1", "2"]);
            expect(document.body.textContent).not.toMatch(/Weber|Keller|Meier/);

            await click("[data-review] [role='switch']");
            expect(rows()).toEqual(["2", "1"]);
            expect(find("[data-absent]")?.textContent).toContain("Meier B");
        });
    });

    it("ends the guided review in the table", async () => {
        const last = { observations: [] };
        await mountPanel(review({ 1: "approved", 2: "approved" }, last));
        expect(find("[data-review-table]")).toBeNull();
        await click("[data-continue]");
        vi.mocked(approveGrades).mockResolvedValue(
            review({ 1: "approved", 2: "approved", 7: "approved", 8: "approved" }, last),
        );
        await press("Enter");

        expect(find("[data-review-table]")).not.toBeNull();
    });
});
