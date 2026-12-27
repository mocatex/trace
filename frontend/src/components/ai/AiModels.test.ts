import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, ref } from "vue";

import { chooseModel, fetchModels, type Ai, type Models } from "@/api/ai";
import { ApiError } from "@/api/errors";
import { i18n } from "@/i18n";

import AiModels from "./AiModels.vue";
import { accountModels, claudeCodeAi, modelOption, tokenAi } from "./testing";

vi.mock("@/api/ai");

let wrapper: VueWrapper | undefined;

/** Like the AI tab: the state lives above and changes with what a save answers. */
async function mountModels(ai: Ai, models: Models | Error = accountModels()): Promise<void> {
    if (models instanceof Error) {
        vi.mocked(fetchModels).mockRejectedValue(models);
    } else {
        vi.mocked(fetchModels).mockResolvedValue(models);
    }
    const state = ref<Ai>(ai);
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(AiModels, {
                        ai: state.value,
                        onChanged: (found: Ai) => {
                            state.value = found;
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

function text(selector: string): string {
    return find(selector)?.textContent.trim() ?? "";
}

/** Opens a select and picks the entry with this text. */
async function pick(selector: string, label: string): Promise<void> {
    const trigger = find(selector);
    trigger?.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, button: 0 }));
    trigger?.click();
    await flushPromises();
    const entry = [...document.querySelectorAll<HTMLElement>("[role='option']")].find(
        (option) => option.textContent.trim() === label,
    );
    expect(entry, `no option "${label}"`).toBeDefined();
    entry?.dispatchEvent(new PointerEvent("pointerup", { bubbles: true }));
    entry?.click();
    await flushPromises();
}

function options(): string[] {
    return [...document.querySelectorAll<HTMLElement>("[role='option'], [role='group'] > div")]
        .map((option) => option.textContent.trim())
        .filter((label) => label !== "");
}

afterEach(() => {
    wrapper?.unmount();
    document.body.innerHTML = "";
    vi.resetAllMocks();
});

describe("AiModels", () => {
    it("lists the current models first, then the older ones under their own label", async () => {
        await mountModels(claudeCodeAi());
        const trigger = find("[data-task='grading'] [data-model]");
        trigger?.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, button: 0 }));
        trigger?.click();
        await flushPromises();

        expect(options()).toEqual([
            "Opus 5.6",
            "Opus 5.5",
            "Sonnet 5.6",
            "Haiku 5.5",
            "Older models",
            "Haiku 4.5",
            "Opus 4.6",
        ]);
        expect(text("[data-task='grading'] [data-picked]")).toBe(
            "Picked by TRACE: the newest when it was first used.",
        );
    });

    it("saves a new model with the effort kept, or the usual one if the model lacks it", async () => {
        await mountModels(
            claudeCodeAi({
                grading: { model: "claude-opus-5-6", effort: "xhigh", by_teacher: false },
            }),
        );
        vi.mocked(chooseModel).mockImplementation((task, model, effort) =>
            Promise.resolve(claudeCodeAi({ [task]: { model, effort, by_teacher: true } })),
        );

        await pick("[data-task='grading'] [data-model]", "Opus 5.5");
        expect(chooseModel).toHaveBeenLastCalledWith("grading", "claude-opus-5-5", "xhigh");

        await pick("[data-task='grading'] [data-model]", "Opus 4.6"); // no "xhigh"
        expect(chooseModel).toHaveBeenLastCalledWith("grading", "claude-opus-4-6", "high");

        await pick("[data-task='grading'] [data-model]", "Haiku 4.5"); // no levels at all
        expect(chooseModel).toHaveBeenLastCalledWith("grading", "claude-haiku-4-5-20251001", null);
        expect(find("[data-task='grading'] [data-effort]")).toBeNull();
        expect(find("[data-task='grading'] [data-picked]")).toBeNull(); // chosen by the teacher
        expect(find("[data-saved]")).not.toBeNull();
    });

    it("saves a new effort level", async () => {
        await mountModels(claudeCodeAi());
        vi.mocked(chooseModel).mockResolvedValue(claudeCodeAi());

        await pick("[data-task='preparing'] [data-effort]", "Medium");

        expect(chooseModel).toHaveBeenCalledWith("preparing", "claude-sonnet-5-6", "medium");
    });

    it("offers a newer model of the kind chosen, without switching", async () => {
        const opus57 = modelOption("claude-opus-5-7", "Opus 5.7");
        await mountModels(
            claudeCodeAi(),
            accountModels({
                models: [opus57, ...accountModels().models],
                newer: { grading: opus57 },
            }),
        );
        expect(text("[data-task='grading'] [data-newer]")).toContain("Opus 5.7 is available.");
        expect(find("[data-task='preparing'] [data-newer]")).toBeNull();
        expect(text("[data-task='grading'] [data-model]")).toBe("Opus 5.6");
        vi.mocked(chooseModel).mockResolvedValue(claudeCodeAi());

        find("[data-use-newer]")?.click();
        await flushPromises();

        expect(chooseModel).toHaveBeenCalledWith("grading", "claude-opus-5-7", "high");
        expect(fetchModels).toHaveBeenCalledTimes(2); // asked again: what's newer now
    });

    it("keeps a model the token's list lacks, and says why the list is short", async () => {
        const kept = tokenAi({
            grading: { model: "claude-opus-5-6", effort: "max", by_teacher: true },
        });
        await mountModels(kept, {
            models: [modelOption("claude-opus-5-5", "Opus 5.5")],
            source: "built_in",
            newer: {},
        });

        expect(text("[data-task='grading'] [data-model]")).toBe("claude-opus-5-6");
        expect(text("[data-task='grading'] [data-effort]")).toBe("Max");
        expect(text("[data-built-in-models]")).toContain("built-in models");
    });

    it("without a login nothing can be chosen", async () => {
        await mountModels(tokenAi({ credentials: "none", grading: null, preparing: null }), {
            ...accountModels(),
            source: "none",
        });

        expect(text("[data-log-in-first]")).toContain("Log in first");
        expect(find("[data-task='grading'] [data-model]")?.hasAttribute("disabled")).toBe(true);
    });

    it("shows why the list can't be read, in the provider's words", async () => {
        await mountModels(
            claudeCodeAi(),
            new ApiError("models_unavailable", [], "Claude Code doesn't start: no such file"),
        );

        expect(text("[data-models-error]")).toContain(
            "The AI provider can't list its models right now.",
        );
        expect(text("[data-models-error]")).toContain("Claude Code doesn't start: no such file");
    });
});
