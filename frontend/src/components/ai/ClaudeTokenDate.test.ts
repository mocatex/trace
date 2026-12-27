import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, ref } from "vue";

import { saveClaudeCode, type Ai } from "@/api/ai";
import { i18n } from "@/i18n";

import ClaudeTokenDate from "./ClaudeTokenDate.vue";
import { tokenAi } from "./testing";

vi.mock("@/api/ai");

let wrapper: VueWrapper | undefined;

/** In the app frame (its (i) needs it), taking each changed state as the AI tab does. */
function mountDate(ai: Ai): VueWrapper {
    const current = ref<Ai>(ai);
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(ClaudeTokenDate, {
                        ai: current.value,
                        onChanged: (found: Ai) => (current.value = found),
                    }),
                ),
        ),
        { global: { plugins: [i18n, ui] } },
    );
    return wrapper;
}

async function type(field: VueWrapper, date: string): Promise<void> {
    await field.get("input").setValue(date);
    await vi.advanceTimersByTimeAsync(600);
    await flushPromises();
}

describe("ClaudeTokenDate", () => {
    beforeEach(() => {
        vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
        vi.setSystemTime(new Date(2026, 11, 27, 14, 0));
    });
    afterEach(() => {
        wrapper?.unmount();
        vi.useRealTimers();
        vi.resetAllMocks();
    });

    it("saves the date, keeping the other option, and shows when the token ends", async () => {
        vi.mocked(saveClaudeCode).mockResolvedValue(
            tokenAi({
                claude_code: {
                    allow_extra_usage: true,
                    token_created_on: "2026-02-01",
                    token_expires_at: "2027-02-01T00:00:00Z",
                },
            }),
        );
        const field = mountDate(
            tokenAi({
                claude_code: {
                    allow_extra_usage: true,
                    token_created_on: null,
                    token_expires_at: null,
                },
            }),
        );

        await type(field, "1.2.26");

        expect(saveClaudeCode).toHaveBeenCalledWith({
            token_created_on: "2026-02-01",
            allow_extra_usage: true,
        });
        expect(field.get("[data-token-expires]").text()).toBe("expires on 01.02.2027");
    });

    it("refuses a date in the future", async () => {
        const field = mountDate(tokenAi());

        await type(field, "1.1.27");

        expect(saveClaudeCode).not.toHaveBeenCalled();
        expect(field.text()).toContain("A token can't be created in the future.");
    });
});
