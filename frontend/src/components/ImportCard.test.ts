import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { DOMWrapper, flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import type { ExerciseSummary } from "@/api/exams";
import {
    fetchImport,
    fetchImports,
    redoDrafts,
    removeImport,
    type ExamImport,
} from "@/api/imports";
import type { Job } from "@/api/jobs";
import { POLL_MS } from "@/composables/useJob";
import { i18n } from "@/i18n";

import ImportCard from "./ImportCard.vue";

vi.mock("@/api/imports", async (original) => ({
    ...(await original<typeof import("@/api/imports")>()),
    fetchImport: vi.fn(),
    fetchImports: vi.fn(),
    redoDrafts: vi.fn(),
    removeImport: vi.fn(),
}));

const confirm = vi.fn();
vi.mock("@/composables/useConfirm", () => ({ useConfirm: () => confirm }));

function job(id: number, status: Job["status"], done = 0, total: number | null = null): Job {
    return {
        id,
        type: "demo",
        exam_id: 1,
        status,
        done,
        total,
        start_at: null,
        end_at: null,
        pause_reason: null,
        resume_after: null,
        error: null,
        created_at: "2026-12-28T10:00:00Z",
        updated_at: "2026-12-28T10:00:00Z",
        finished_at: null,
    };
}

function record(changes: Partial<ExamImport> = {}): ExamImport {
    return {
        id: 3,
        form_id: 8,
        created_at: "2026-12-28T10:00:00Z",
        files: [{ name: "exam.pdf", kind: "pdf", pages: 3, bytes: 1000 }],
        job: job(10, "running"),
        draft_job: null,
        finished_at: null,
        model: "claude-sonnet-5-6",
        exercise_ids: [],
        notes: [],
        ...changes,
    };
}

const PASS_1_DONE: Partial<ExamImport> = {
    job: job(10, "done"),
    exercise_ids: [21, 22],
    notes: [
        { code: "label_taken", text: "", text_html: "", label: "1", now: "3", name: "" },
        {
            code: "ai",
            text: "**Exercise 4** has no points.",
            text_html: "<p><strong>Exercise 4</strong> has no points.</p>",
            label: "",
            now: "",
            name: "",
        },
    ],
};

function exercise(id: number, aiDraft: ExerciseSummary["ai_draft"]): ExerciseSummary {
    return { id, import_id: 3, ai_draft: aiDraft } as ExerciseSummary;
}

let wrapper: VueWrapper | undefined;
const changed = vi.fn();

async function mountCard(exercises: ExerciseSummary[] = []): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(ImportCard, { formId: 8, exercises, changeable: true, onChanged: changed }),
                ),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

function button(label: string): DOMWrapper<HTMLButtonElement> {
    const found = [...document.querySelectorAll("button")].find(
        (b) => b.textContent.trim() === label || b.getAttribute("aria-label") === label,
    );
    if (!found) {
        throw new Error(`no button "${label}"`);
    }
    return new DOMWrapper(found);
}

describe("ImportCard", () => {
    beforeEach(() => {
        i18n.global.locale.value = "en";
        localStorage.clear();
        vi.useFakeTimers();
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.useRealTimers();
        vi.clearAllMocks();
    });

    it("follows both passes and has the exercises reloaded as they change", async () => {
        vi.mocked(fetchImports).mockResolvedValue([record()]);
        vi.mocked(fetchImport)
            .mockResolvedValueOnce(record({ ...PASS_1_DONE, draft_job: job(11, "running", 0, 2) }))
            .mockResolvedValueOnce(record({ ...PASS_1_DONE, draft_job: job(11, "running", 1, 2) }))
            .mockResolvedValue(record({ ...PASS_1_DONE, draft_job: job(11, "done", 2, 2) }));
        await mountCard();
        expect(document.body.textContent).toContain("Reading the exam …");

        await vi.advanceTimersByTimeAsync(POLL_MS);
        expect(document.body.textContent).toContain(
            "Writing rubric drafts and checking solutions: 0 / 2",
        );
        expect(document.body.textContent).toContain(
            "Exercise 1 already existed: the imported one is now 3.",
        );
        expect(document.querySelector("[data-import-card] strong")?.textContent).toBe("Exercise 4");
        await vi.advanceTimersByTimeAsync(POLL_MS * 2);
        expect(document.body.textContent).toContain(
            "2 exercises imported: check each before grading",
        );
        expect(changed).toHaveBeenCalledTimes(3); // pass 1 done, one draft, pass 2 done

        await vi.advanceTimersByTimeAsync(POLL_MS * 5);
        expect(fetchImport).toHaveBeenCalledTimes(3); // nothing changes any more
    });

    it("offers to redo the drafts that failed", async () => {
        const done = record({ ...PASS_1_DONE, draft_job: job(11, "done", 2, 2) });
        vi.mocked(fetchImports).mockResolvedValue([done]);
        vi.mocked(redoDrafts).mockResolvedValue(
            record({ ...PASS_1_DONE, draft_job: job(12, "queued") }),
        );
        vi.mocked(fetchImport).mockResolvedValue(done);
        await mountCard([exercise(21, "done"), exercise(22, "failed")]);

        expect(document.body.textContent).toContain("The AI couldn't draft 1 exercise");
        await button("Redo failed drafts").trigger("click");
        await flushPromises();
        expect(redoDrafts).toHaveBeenCalledWith(3);
        expect(document.body.textContent).toContain("Rubric drafts start soon …");
    });

    it("removes the imported exercises after asking", async () => {
        vi.mocked(fetchImports).mockResolvedValue([
            record({ ...PASS_1_DONE, draft_job: job(11, "done", 2, 2) }),
        ]);
        confirm.mockResolvedValue(true);
        await mountCard();

        await button("Remove imported exercises").trigger("click");
        await flushPromises();
        expect(confirm).toHaveBeenCalled();
        expect(removeImport).toHaveBeenCalledWith(3);
        expect(changed).toHaveBeenCalled();
        expect(document.querySelector("[data-import-card]")).toBeNull();
    });

    it("stays closed once closed", async () => {
        vi.mocked(fetchImports).mockResolvedValue([
            record({ ...PASS_1_DONE, draft_job: job(11, "done", 2, 2) }),
        ]);
        await mountCard();

        await button("Close").trigger("click");
        await flushPromises();
        expect(document.querySelector("[data-import-card]")).toBeNull();

        wrapper?.unmount();
        await mountCard();
        expect(document.querySelector("[data-import-card]")).toBeNull();
    });
});
