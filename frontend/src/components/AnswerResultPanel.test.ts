import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, ref } from "vue";

import { fetchAnswerDetail, regradeAnswer, saveNote, type AnswerDetail } from "@/api/grading";
import {
    approveGrades,
    saveOwnGrade,
    takeBackApprovals,
    takePointsBack,
    type Review,
    type ReviewItem,
} from "@/api/review";
import { i18n } from "@/i18n";
import type { Reviewing, Stop } from "@/review";

import AnswerResultPanel from "./AnswerResultPanel.vue";

vi.mock("@/api/grading");
vi.mock("@/api/review");
vi.mock("@/api/exercises");

function detail(sheetId: number, changes: Partial<AnswerDetail> = {}): AnswerDetail {
    return {
        answer: {
            sheet_id: sheetId,
            copy_id: 1,
            copy_number: 7,
            pseudonym: "K7M2-Q9XD",
            student: { id: 1, last_name: "Keller", first_name: "Ben" },
            state: "graded",
            points: 3,
            flags: [{ type: "ambiguous", reason: "Two results given", region_hint: "" }],
            warnings: [],
            parts: [{ page: 1, on_copy: true, picture_url: "/p/1", grid_url: "/g/1", frame: null }],
            own: false,
            vetoed: false,
            example: false,
            released: false,
        },
        exercise_id: 5,
        label: "2",
        title: null,
        max_points: 4,
        own_grade: null,
        point_step: 0.5,
        criteria: [
            { id: "setup", description: "Set up correctly", max_points: 3 },
            { id: "result", description: "Correct result", max_points: 1 },
        ],
        grade: {
            id: 9,
            outcome: "graded",
            points: 3,
            transcription: "int x = 5;",
            breakdown: [
                {
                    criterion_id: "setup",
                    description: "Set up correctly",
                    max_points: 3,
                    points: 2,
                    comment: "The loop starts at 1.",
                },
                {
                    criterion_id: "result",
                    description: "Correct result",
                    max_points: 1,
                    points: 1,
                    comment: "",
                },
            ],
            feedback: "Good start. Check where the loop begins.",
            flags: [{ type: "ambiguous", reason: "Two results given", region_hint: "" }],
            rubric_version: 1,
            teacher_context: null,
            created_at: "2026-12-27T10:00:00Z",
        },
        calls: [
            {
                id: 2,
                attempt: 2,
                status: "ok",
                error: null,
                backend: "fake",
                model: "fake-grader",
                prompt_version: "grade_v1",
                input_tokens: 1200,
                output_tokens: 140,
                duration_ms: 1500,
                response_raw: '{"points": 3}',
                of_grade: true,
                created_at: "2026-12-27T10:00:00Z",
            },
            {
                id: 1,
                attempt: 1,
                status: "invalid",
                error: "The points don't add up",
                backend: "fake",
                model: "fake-grader",
                prompt_version: "grade_v1",
                input_tokens: 1200,
                output_tokens: 140,
                duration_ms: 1400,
                response_raw: '{"points": 9}',
                of_grade: false,
                created_at: "2026-12-27T09:59:58Z",
            },
        ],
        warnings: [],
        example: null,
        note: null,
        regrading: null,
        ...changes,
    };
}

function regrading(status: string, error: string | null = null): AnswerDetail["regrading"] {
    return { status, error } as AnswerDetail["regrading"];
}

const changed = vi.fn();
let wrapper: VueWrapper | undefined;
const stop = ref<Stop | undefined>();
const reviewing = ref<Reviewing | undefined>();

async function mountPanel(
    open: number,
    make: (id: number) => AnswerDetail = (id) => detail(id),
): Promise<void> {
    vi.mocked(fetchAnswerDetail).mockImplementation((id) => Promise.resolve(make(id)));
    stop.value = open;
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(AnswerResultPanel, {
                        order: [10, 20, 30],
                        stop: stop.value,
                        "onUpdate:stop": (id: Stop | undefined) => (stop.value = id),
                        onChanged: changed,
                        reviewing: reviewing.value,
                        onReviewed: (review: Review) => {
                            if (reviewing.value) {
                                reviewing.value = { ...reviewing.value, review };
                            }
                        },
                    }),
                ),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
}

function find(selector: string): HTMLElement | null {
    return document.querySelector<HTMLElement>(selector);
}

function texts(selector: string): string[] {
    return [...document.querySelectorAll<HTMLElement>(selector)].map((e) =>
        e.textContent.replaceAll(/\s+/g, " ").trim(),
    );
}

describe("AnswerResultPanel", () => {
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("shows what the AI made of the answer", async () => {
        await mountPanel(20);
        expect(find("[data-total]")?.textContent.trim()).toBe("3 / 4");
        expect(texts("[data-flag]")[0]).toContain("Unclear how to grade");
        expect(texts("[data-flag]")[0]).toContain("Two results given");
        expect(find("[data-transcription]")?.textContent).toBe("int x = 5;");
        const criteria = [...document.querySelectorAll("[data-criterion]")].map((row) =>
            [...row.querySelectorAll("span")].map((span) => span.textContent.trim()),
        );
        expect(criteria).toEqual([
            ["Set up correctly", "The loop starts at 1.", "2 / 3"],
            ["Correct result", "1 / 1"],
        ]);
        expect(find("[data-feedback]")?.textContent.trim()).toBe(
            "Good start. Check where the loop begins.",
        );
    });

    it("shows a consistency warning with the answers it compared", async () => {
        const warning = {
            id: 9,
            type: "consistency",
            description: "Same mistake as another answer, 2 points apart.",
            pseudonyms: ["K7M2-Q9XD", "ABCD-1234"],
            acknowledged_at: null,
        };
        vi.mocked(fetchAnswerDetail).mockImplementation((id) =>
            Promise.resolve(detail(id, { warnings: [warning] })),
        );
        stop.value = 20;
        wrapper = mount(
            defineComponent(
                () => () => h(UApp, () => h(AnswerResultPanel, { order: [20], stop: stop.value })),
            ),
            { global: { plugins: [i18n, ui] }, attachTo: document.body },
        );
        await flushPromises();
        const [shown] = texts("[data-warning]");
        expect(shown).toContain("Check consistency");
        expect(shown).toContain(
            "Same mistake as another answer, 2 points apart. Compared with: ABCD-1234.",
        );
    });

    it("keeps the AI calls folded, with the raw answer on request", async () => {
        await mountPanel(20);
        expect(find("[data-call]")).toBeNull();
        find("[data-calls] [data-toggle]")?.click();
        await flushPromises();
        expect(texts("[data-call]")[0]).toContain("Attempt 2");
        expect(texts("[data-call]")[1]).toContain("Rejected by TRACE");
        expect(texts("[data-call]")[1]).toContain("The points don't add up");
        expect(find("[data-raw]")).toBeNull();
        document.querySelectorAll<HTMLElement>("[data-raw-toggle]")[1]?.click();
        await flushPromises();
        expect(find("[data-raw]")?.textContent).toBe('{\n  "points": 9\n}'); // laid out
    });

    it("goes to the previous and next answer with the arrow keys", async () => {
        await mountPanel(20);
        document.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight" }));
        await flushPromises();
        expect(stop.value).toBe(30);
        expect(fetchAnswerDetail).toHaveBeenLastCalledWith(30);
        document.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight" }));
        await flushPromises();
        expect(stop.value).toBe(30); // the last one
        document.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft" }));
        await flushPromises();
        document.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft" }));
        await flushPromises();
        expect(stop.value).toBe(10);
    });

    it("says when an answer hasn't been graded yet", async () => {
        vi.mocked(fetchAnswerDetail).mockResolvedValue(detail(10, { grade: null, calls: [] }));
        stop.value = 10;
        wrapper = mount(
            defineComponent(
                () => () => h(UApp, () => h(AnswerResultPanel, { order: [10], stop: stop.value })),
            ),
            { global: { plugins: [i18n, ui] }, attachTo: document.body },
        );
        await flushPromises();
        expect(find("[data-not-graded]")).not.toBeNull();
        expect(find("[data-calls]")).toBeNull();
    });
    it("grades an answer again with a note, which then stays with it", async () => {
        await mountPanel(20);
        const note = "The student wrote x = 5, not x = 3.";
        vi.mocked(saveNote).mockResolvedValue(detail(20, { note }));
        vi.mocked(regradeAnswer).mockResolvedValue(
            detail(20, { note, regrading: { status: "queued" } as AnswerDetail["regrading"] }),
        );
        find("[data-grade-again]")?.click();
        await flushPromises();
        const field = find("[data-note-form] textarea") as HTMLTextAreaElement;
        field.value = note;
        field.dispatchEvent(new Event("input"));
        find("[data-send-again]")?.click();
        await flushPromises();
        expect(saveNote).toHaveBeenCalledWith(20, note);
        expect(regradeAnswer).toHaveBeenCalledWith(20);
        expect(find("[data-regrading]")).not.toBeNull();
        expect(find("[data-grade-again]")).toBeNull();
        expect(find("[data-note]")?.textContent).toContain(note);
        expect(find("[data-note-used]")?.textContent).toContain("without this note");
        // While it waits, the note can't change.
        expect(document.querySelector<HTMLButtonElement>("[data-remove-note]")?.disabled).toBe(
            true,
        );
    });

    it("removes the note", async () => {
        await mountPanel(20, (id) => detail(id, { note: "x = 5" }));
        vi.mocked(saveNote).mockResolvedValue(detail(20));
        find("[data-remove-note]")?.click();
        await flushPromises();
        expect(saveNote).toHaveBeenCalledWith(20, "");
        expect(find("[data-note]")).toBeNull();
    });

    it("grades again without saving when the note is unchanged", async () => {
        await mountPanel(20);
        vi.mocked(regradeAnswer).mockResolvedValue(detail(20));
        find("[data-grade-again]")?.click();
        await flushPromises();
        find("[data-send-again]")?.click();
        await flushPromises();
        expect(saveNote).not.toHaveBeenCalled();
        expect(regradeAnswer).toHaveBeenCalledWith(20);
    });

    it("offers no new grading for a blank answer", async () => {
        await mountPanel(20, (id) =>
            detail(id, { answer: { ...detail(id).answer, state: "blank" } }),
        );
        expect(find("[data-grade-again]")).toBeNull();
    });

    it("leaves the arrow keys to the note while it's written", async () => {
        await mountPanel(20);
        find("[data-grade-again]")?.click();
        await flushPromises();
        const key = new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true });
        find("[data-note-form] textarea")?.dispatchEvent(key);
        await flushPromises();
        expect(stop.value).toBe(20);
        expect(find("[data-note-form]")).not.toBeNull();
    });

    it("says why an answer waits for its new grade, or that it failed", async () => {
        await mountPanel(20, (id) => detail(id, { regrading: regrading("queued") }));
        expect(find("[data-regrading]")?.textContent).toContain("In line to be graded again");
        wrapper?.unmount();
        document.body.innerHTML = "";
        const failed = regrading("failed", "Claude Code isn't logged in");
        await mountPanel(20, (id) => detail(id, { regrading: failed }));
        expect(find("[data-regrading]")).toBeNull();
        expect(find("[data-regrade-failed]")?.textContent).toContain("isn't logged in");
        expect(find("[data-grade-again]")).not.toBeNull(); // to try once more
    });

    it("follows a new grade to its end, also after another answer was opened", async () => {
        vi.useFakeTimers();
        try {
            let running = true;
            await mountPanel(20, (id) =>
                detail(id, { regrading: id === 20 && running ? regrading("running") : null }),
            );
            stop.value = 30;
            await flushPromises();
            expect(changed).not.toHaveBeenCalled();
            running = false;
            await vi.advanceTimersByTimeAsync(1500);
            expect(changed).toHaveBeenCalledOnce();
            expect(stop.value).toBe(30);
            expect(find("[data-answer-detail]")).not.toBeNull();
            vi.mocked(fetchAnswerDetail).mockClear();
            await vi.advanceTimersByTimeAsync(5000);
            expect(fetchAnswerDetail).not.toHaveBeenCalled(); // nothing left to follow
        } finally {
            vi.useRealTimers();
        }
    });
});

function item(sheet: number, state: ReviewItem["state"] = "open"): ReviewItem {
    return {
        sheet_id: sheet,
        copy_id: 1,
        exercise_id: 5,
        grade_id: sheet + 1,
        outcome: "graded",
        reason: "sample",
        state,
    };
}

/** As the backend answers: the decided answers are no longer open. */
function reviewWith(states: Record<number, ReviewItem["state"]>): Review {
    return {
        items: [10, 20, 30].map((id) => item(id, states[id] ?? "open")),
        exercises: [],
        regrades: [],
        grading: [],
        copies: [],
        absent: [],
    };
}

async function press(key: string, init: KeyboardEventInit = {}): Promise<void> {
    (document.activeElement ?? document.body).dispatchEvent(
        new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...init }),
    );
    await flushPromises();
}

/** With a grade id of its own per answer: the sheet's id + 1. */
function own(id: number, grade: Partial<NonNullable<AnswerDetail["grade"]>> = {}): AnswerDetail {
    const found: AnswerDetail = detail(id);
    return { ...found, grade: found.grade && { ...found.grade, id: id + 1, ...grade } };
}

function pointsFields(): HTMLInputElement[] {
    return [...document.querySelectorAll<HTMLInputElement>("[data-own-form] li input")];
}

async function type(input: HTMLInputElement | undefined, value: string): Promise<void> {
    if (!input) {
        throw new Error("no such field");
    }
    input.focus();
    input.value = value;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    await flushPromises();
}

describe("AnswerResultPanel in the review", () => {
    beforeEach(() => {
        Element.prototype.scrollIntoView = vi.fn(); // jsdom has none
        reviewing.value = { examId: 3, goOn: true, review: reviewWith({}) };
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        reviewing.value = undefined;
        vi.clearAllMocks();
    });

    it("approves with Enter and goes on to the next open answer", async () => {
        reviewing.value = { examId: 3, goOn: true, review: reviewWith({ 20: "approved" }) };
        vi.mocked(approveGrades).mockResolvedValue(reviewWith({ 10: "approved", 20: "approved" }));
        await mountPanel(10, (id) => own(id));

        await press("Enter");

        expect(approveGrades).toHaveBeenCalledWith(3, [11]);
        expect(stop.value).toBe(30);
    });

    it("closes after the last open answer", async () => {
        vi.mocked(approveGrades).mockResolvedValue(
            reviewWith({ 10: "approved", 20: "approved", 30: "approved" }),
        );
        await mountPanel(30, (id) => own(id));

        await press("Enter");

        expect(stop.value).toBeUndefined();
    });

    it("stays on the answer outside the Review step", async () => {
        reviewing.value = { examId: 3, goOn: false, review: reviewWith({}) };
        vi.mocked(approveGrades).mockResolvedValue(reviewWith({ 10: "approved" }));
        await mountPanel(10, (id) => own(id));

        await press("Enter");

        expect(stop.value).toBe(10);
        expect(find("[data-review-line]")?.textContent).toContain("Approved");
    });

    it("takes the last approval back with Z and returns to it", async () => {
        vi.mocked(approveGrades).mockResolvedValue(reviewWith({ 10: "approved" }));
        vi.mocked(takeBackApprovals).mockResolvedValue(reviewWith({}));
        await mountPanel(10, (id) => own(id));
        await press("Enter");
        expect(stop.value).toBe(20);

        await press("z");

        expect(takeBackApprovals).toHaveBeenCalledWith(3, [11]);
        expect(stop.value).toBe(10);
    });

    it("ignores the keys of the review when nothing can be decided", async () => {
        reviewing.value = undefined;
        await mountPanel(10, (id) => own(id));

        await press("Enter");
        await press("e");

        expect(approveGrades).not.toHaveBeenCalled();
        expect(find("[data-own-form]")).toBeNull();
        expect(find("[data-review-bar]")).toBeNull();
    });

    it("decides nothing on an answer whose report is out, during a late exam", async () => {
        const released = { ...detail(10).answer, released: true };
        const exercise = {
            exercise_id: 5,
            label: "1",
            title: null,
            max_points: 5,
            answers: [released],
            cohort: "done" as const,
            observations: [],
        };
        const review: Review = { ...reviewWith({ 10: "approved" }), exercises: [exercise] };
        reviewing.value = { examId: 3, goOn: true, review };
        await mountPanel(10, (id) => ({ ...own(id), answer: released }));

        await press("z");
        await press("e");

        expect(takeBackApprovals).not.toHaveBeenCalled();
        expect(find("[data-own-form]")).toBeNull();
        expect(find("[data-review-bar]")).toBeNull();
        expect(find("[data-grade-again]")).toBeNull();
    });

    it("doesn't approve an answer without a usable result: Enter opens the own points", async () => {
        await mountPanel(10, (id) => {
            const failed = own(id, { outcome: "failed", points: null, breakdown: [] });
            return { ...failed, answer: { ...failed.answer, state: "failed", points: null } };
        });

        await press("Enter");

        expect(approveGrades).not.toHaveBeenCalled();
        expect(pointsFields().map((input) => input.value)).toEqual(["", ""]);
    });

    it("asks for a reason once the AI's points change, then saves and goes on", async () => {
        vi.mocked(saveOwnGrade).mockImplementation((id) => Promise.resolve(own(id)));
        await mountPanel(10, (id) => own(id));
        await press("e");
        expect(pointsFields().map((input) => input.value)).toEqual(["2", "1"]);
        expect(find("[data-reason]")).toBeNull();

        await type(pointsFields()[0], "0.5");
        expect(find("[data-own-total]")?.textContent).toContain("1.5");
        expect(find("[data-comment-kept]")).not.toBeNull();
        await press("Enter", { ctrlKey: true });
        expect(saveOwnGrade).not.toHaveBeenCalled();

        document.querySelectorAll<HTMLElement>("[data-reason] [role=radio]")[2]?.click();
        await flushPromises();
        await press("Enter", { ctrlKey: true });

        expect(saveOwnGrade).toHaveBeenCalledWith(10, {
            ai_grade_id: 11,
            breakdown: {
                setup: { points: 0.5, comment: "The loop starts at 1." },
                result: { points: 1, comment: "" },
            },
            feedback: "Good start. Check where the loop begins.",
            reason: "too_generous",
            note: "",
        });
        expect(changed).toHaveBeenCalled();
        expect(stop.value).toBe(20);
    });

    it("takes own points back with Z, not the decision before them", async () => {
        vi.mocked(approveGrades).mockResolvedValue(reviewWith({ 10: "approved" }));
        vi.mocked(saveOwnGrade).mockImplementation((id) =>
            Promise.resolve({
                ...own(id),
                own_grade: {
                    id: 70,
                    points: 3,
                    breakdown: [],
                    feedback: "",
                    reason: null,
                    note: "",
                    created_at: "2026-12-29T10:00:00Z",
                },
            }),
        );
        vi.mocked(takePointsBack).mockResolvedValue(reviewWith({ 10: "approved" }));
        await mountPanel(10, (id) => own(id));
        await press("Enter");
        await press("e");
        await press("Enter", { metaKey: true });
        expect(saveOwnGrade).toHaveBeenCalledOnce();
        expect(stop.value).toBe(30);

        await press("z");

        expect(takePointsBack).toHaveBeenCalledWith(3, [70]);
        expect(takeBackApprovals).not.toHaveBeenCalled();
        expect(stop.value).toBe(20);
    });

    it("saves own points for the AI grade the form was opened on", async () => {
        vi.mocked(saveOwnGrade).mockImplementation((id) => Promise.resolve(own(id)));
        await mountPanel(10, (id) => own(id));
        await press("e");
        vi.mocked(fetchAnswerDetail).mockImplementation((id) =>
            Promise.resolve(own(id, { id: 99 })),
        );
        const newer: Review = reviewWith({});
        reviewing.value = {
            examId: 3,
            goOn: true,
            review: {
                ...newer,
                items: newer.items.map((i) => (i.sheet_id === 10 ? { ...i, grade_id: 99 } : i)),
            },
        };
        await flushPromises();
        await press("Enter", { metaKey: true });

        const [, sent] = vi.mocked(saveOwnGrade).mock.calls[0] ?? [];
        expect(sent?.ai_grade_id).toBe(11); // the backend then says it was replaced
    });

    it("shows points it had to adjust before saving them", async () => {
        vi.mocked(saveOwnGrade).mockImplementation((id) => Promise.resolve(own(id)));
        await mountPanel(10, (id) => own(id));
        await press("e");
        await type(pointsFields()[1], "9");
        await press("Enter", { metaKey: true });
        expect(saveOwnGrade).not.toHaveBeenCalled();
        expect(find("[data-adjusted]")).not.toBeNull();

        await press("Enter", { metaKey: true });
        expect(saveOwnGrade).toHaveBeenCalledOnce();
    });

    it("cancels own points with Escape and stays open", async () => {
        await mountPanel(10, (id) => own(id));
        await press("e");

        await press("Escape");

        expect(find("[data-own-form]")).toBeNull();
        expect(stop.value).toBe(10);
    });

    it("shows own points as the result, with the AI's grade below", async () => {
        await mountPanel(10, (id) => ({
            ...own(id),
            answer: { ...own(id).answer, own: true, points: 1.5 },
            own_grade: {
                id: 70,
                points: 1.5,
                breakdown: own(id).grade?.breakdown ?? [],
                feedback: "From the teacher",
                reason: "misread",
                note: "",
                created_at: "2026-12-29T10:00:00Z",
            },
        }));

        expect(find("[data-total]")?.textContent).toContain("1.5");
        expect(find("[data-state-badge]")?.textContent).toContain("Your points");
        expect(find("[data-feedback]")?.textContent).toContain("From the teacher");
        expect(find("[data-own-reason]")?.textContent).toContain("Misread");
        expect(find("[data-ai-grade]")?.textContent).toContain("3 / 4");
    });
});
