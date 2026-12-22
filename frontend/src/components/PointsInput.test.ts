import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it } from "vitest";
import { defineComponent, h, ref, type Ref } from "vue";

import { i18n } from "@/i18n";

import PointsInput from "./PointsInput.vue";

let wrapper: VueWrapper | undefined;

/** A points field bound to `value`, as a page would use it. */
function mountField(
    start: number | null,
    props: Record<string, unknown> = {},
): { value: Ref<number | null>; input: HTMLInputElement } {
    const value = ref<number | null>(start);
    wrapper = mount(
        defineComponent(
            () => () =>
                h(PointsInput, {
                    ...props,
                    modelValue: value.value,
                    "onUpdate:modelValue": (v: number | null) => (value.value = v),
                }),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    return { value, input: wrapper.get("input").element };
}

async function type(input: HTMLInputElement, text: string): Promise<void> {
    input.dispatchEvent(new FocusEvent("focus"));
    input.value = text;
    input.dispatchEvent(new Event("input"));
    await flushPromises();
}

async function leave(input: HTMLInputElement): Promise<void> {
    input.dispatchEvent(new FocusEvent("blur"));
    await flushPromises();
}

afterEach(() => {
    wrapper?.unmount();
});

describe("PointsInput", () => {
    it("passes the value on while typing, with a point or a comma", async () => {
        const { value, input } = mountField(48);
        await type(input, "47,");
        expect(value.value).toBe(47);
        await type(input, "47,5");
        expect(value.value).toBe(47.5);
        expect(input.value).toBe("47,5"); // left as typed until leaving the field
        await leave(input);
        expect(input.value).toBe("47.5");
    });

    it("keeps the last valid value for what isn't points", async () => {
        const { value, input } = mountField(48);
        await type(input, "4.555");
        expect(value.value).toBe(48);
        await leave(input);
        expect(input.value).toBe("48");
    });

    it("moves a value outside the limits to the nearest one on leaving", async () => {
        const { value, input } = mountField(5, { max: 100, step: 1 });
        await type(input, "150");
        expect(value.value).toBe(5); // not passed on while out of range
        await leave(input);
        expect(value.value).toBe(100);
    });

    it("gives null for an empty field", async () => {
        const { value, input } = mountField(48);
        await type(input, "");
        await leave(input);
        expect(value.value).toBeNull();
    });

    it("steps with the arrow keys and the buttons", async () => {
        const { value, input } = mountField(47.75, { step: 0.5 });
        input.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowUp" }));
        await flushPromises();
        expect(value.value).toBe(48.25);
        await wrapper?.get("button[aria-label='Less']").trigger("click");
        expect(value.value).toBe(47.75);
        expect(input.value).toBe("47.75");
    });
});
