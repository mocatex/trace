import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import { i18n } from "@/i18n";
import type { Schedule } from "@/schedule";

import ScheduleModal from "./ScheduleModal.vue";

let wrapper: VueWrapper | undefined;
let closed: (Schedule | undefined)[] = [];

async function mountModal(props: {
    start?: Date | null;
    startTime?: string;
    endTime?: string | null;
}): Promise<void> {
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(ScheduleModal, {
                        title: "Schedule the grading run",
                        confirmLabel: "Schedule",
                        start: props.start ?? null,
                        startTime: props.startTime ?? "02:00",
                        endTime: props.endTime ?? null,
                        open: true,
                        onClose: (schedule?: Schedule) => closed.push(schedule),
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

describe("ScheduleModal", () => {
    beforeEach(() => {
        vi.useFakeTimers({ toFake: ["Date"] });
        vi.setSystemTime(new Date(2026, 11, 27, 14, 0)); // 27.12.2026 14:00
        closed = [];
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.useRealTimers();
    });

    it("suggests the next 02:00 and runs until every answer is graded", async () => {
        await mountModal({});
        expect(find("[data-schedule-summary]")?.textContent).toBe(
            "Starts at 28.12.2026 02:00 and runs until every answer is graded.",
        );
        find("[data-schedule-confirm]")?.click();
        expect(closed).toEqual([
            { start_at: new Date(2026, 11, 28, 2, 0).toISOString(), end_at: null },
        ]);
    });

    it("pauses by itself at the end time, the morning after a late start", async () => {
        await mountModal({ startTime: "22:00", endTime: "06:00" });
        expect(find("[data-schedule-summary]")?.textContent).toBe(
            "Starts at 22:00 and pauses by itself at 28.12.2026 06:00.",
        );
        find("[data-schedule-confirm]")?.click();
        expect(closed).toEqual([
            {
                start_at: new Date(2026, 11, 27, 22, 0).toISOString(),
                end_at: new Date(2026, 11, 28, 6, 0).toISOString(),
            },
        ]);
    });

    it("refuses a start that has passed", async () => {
        await mountModal({ start: new Date(2026, 11, 27, 9, 0) }); // a run's own, now past
        expect(find("[data-schedule-past]")).not.toBeNull();
        expect(find("[data-schedule-confirm]")?.hasAttribute("disabled")).toBe(true);
        find("[data-schedule-confirm]")?.click();
        expect(closed).toEqual([]);
    });
});
