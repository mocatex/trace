import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { DOMWrapper, flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import { ApiError } from "@/api/errors";
import { requestAiDraft, type Exercise } from "@/api/exercises";
import { i18n } from "@/i18n";

import AiDraftModal from "./AiDraftModal.vue";

vi.mock("@/api/exercises", async (original) => ({
    ...(await original<typeof import("@/api/exercises")>()),
    requestAiDraft: vi.fn(),
}));

const EXERCISE = { id: 7, label: "2a" } as Exercise;
const STARTED = { id: 7, label: "2a", ai_draft: "waiting" } as Exercise;

let wrapper: VueWrapper | undefined;

async function openDialog(): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(
            () => () => h(UApp, () => h(AiDraftModal, { exercise: EXERCISE, open: true })),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

function startButton(): DOMWrapper<HTMLButtonElement> {
    const found = document.querySelector<HTMLButtonElement>("[data-draft-start]");
    if (!found) {
        throw new Error("no start button");
    }
    return new DOMWrapper(found);
}

describe("AiDraftModal", () => {
    beforeEach(() => {
        i18n.global.locale.value = "en";
        vi.mocked(requestAiDraft).mockResolvedValue(STARTED);
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("starts a draft from the task alone, and closes with the exercise", async () => {
        const dialog = await openDialog();
        expect(document.body.textContent).toContain("Draft the rubric of exercise 2a with AI");
        expect(document.body.textContent).toContain("Without a scheme");

        await startButton().trigger("click");
        await flushPromises();

        expect(requestAiDraft).toHaveBeenCalledWith(7, "");
        expect(dialog.findComponent(AiDraftModal).emitted("close")).toEqual([[STARTED]]);
    });

    it("sends the teacher's scheme", async () => {
        await openDialog();
        const field = new DOMWrapper(
            document.querySelector<HTMLTextAreaElement>("[data-draft-scheme]") ??
                document.createElement("textarea"),
        );
        await field.setValue("2 P loop, 1 P output");
        expect(document.body.textContent).toContain("turns your scheme into the rubric");

        await startButton().trigger("click");
        await flushPromises();

        expect(requestAiDraft).toHaveBeenCalledWith(7, "2 P loop, 1 P output");
    });

    it("stays open with the error when the draft can't start", async () => {
        vi.mocked(requestAiDraft).mockRejectedValue(new ApiError("draft_running"));
        const dialog = await openDialog();

        await startButton().trigger("click");
        await flushPromises();

        expect(document.body.textContent).toContain("The AI is already drafting this rubric.");
        expect(dialog.findComponent(AiDraftModal).emitted("close")).toBeUndefined();
    });
});
