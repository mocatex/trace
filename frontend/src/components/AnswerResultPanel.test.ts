import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, ref } from "vue";

import { fetchAnswerDetail, regradeAnswer, saveNote, type AnswerDetail } from "@/api/grading";
import { i18n } from "@/i18n";

import AnswerResultPanel from "./AnswerResultPanel.vue";

vi.mock("@/api/grading");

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
            example: false,
        },
        exercise_id: 5,
        label: "2",
        title: null,
        max_points: 4,
        own_grade: null,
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
const sheetId = ref<number | undefined>();

async function mountPanel(
    open: number,
    make: (id: number) => AnswerDetail = (id) => detail(id),
): Promise<void> {
    vi.mocked(fetchAnswerDetail).mockImplementation((id) => Promise.resolve(make(id)));
    sheetId.value = open;
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(AnswerResultPanel, {
                        order: [10, 20, 30],
                        sheetId: sheetId.value,
                        "onUpdate:sheetId": (id: number | undefined) => (sheetId.value = id),
                        onChanged: changed,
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
        sheetId.value = 20;
        wrapper = mount(
            defineComponent(
                () => () =>
                    h(UApp, () => h(AnswerResultPanel, { order: [20], sheetId: sheetId.value })),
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
        expect(sheetId.value).toBe(30);
        expect(fetchAnswerDetail).toHaveBeenLastCalledWith(30);
        document.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight" }));
        await flushPromises();
        expect(sheetId.value).toBe(30); // the last one
        document.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft" }));
        await flushPromises();
        document.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft" }));
        await flushPromises();
        expect(sheetId.value).toBe(10);
    });

    it("says when an answer hasn't been graded yet", async () => {
        vi.mocked(fetchAnswerDetail).mockResolvedValue(detail(10, { grade: null, calls: [] }));
        sheetId.value = 10;
        wrapper = mount(
            defineComponent(
                () => () =>
                    h(UApp, () => h(AnswerResultPanel, { order: [10], sheetId: sheetId.value })),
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
        expect(sheetId.value).toBe(20);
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
            sheetId.value = 30;
            await flushPromises();
            expect(changed).not.toHaveBeenCalled();
            running = false;
            await vi.advanceTimersByTimeAsync(1500);
            expect(changed).toHaveBeenCalledOnce();
            expect(sheetId.value).toBe(30);
            expect(find("[data-answer-detail]")).not.toBeNull();
            vi.mocked(fetchAnswerDetail).mockClear();
            await vi.advanceTimersByTimeAsync(5000);
            expect(fetchAnswerDetail).not.toHaveBeenCalled(); // nothing left to follow
        } finally {
            vi.useRealTimers();
        }
    });
});
