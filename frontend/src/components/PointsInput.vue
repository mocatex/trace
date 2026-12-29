<script setup lang="ts">
/**
 * A number field for points (and other small numbers). Takes "47.5" or "47,5" and passes
 * every valid value on while typing, so tables and hints next to it follow at once.
 * On leaving the field it's tidied up ("47,50" → "47.5"): a value outside min–max moves to
 * the nearest limit, and anything that isn't a number goes back to the last valid value.
 * − and +, or the arrow keys, move by `step`. Empty gives `null`.
 */
import { computed, nextTick, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import { parsePoints, roundPoints } from "@/format";

const props = withDefaults(
    defineProps<{
        step?: number;
        min?: number;
        max?: number;
        placeholder?: string;
        disabled?: boolean;
    }>(),
    { step: 0.5, min: 0, max: undefined, placeholder: undefined, disabled: false },
);
const model = defineModel<number | null>({ required: true });
const emit = defineEmits<{
    /** What was typed is outside min–max: the field moved to the nearest limit. */
    adjusted: [];
}>();

const { t } = useI18n();

/** Always with a decimal point, as the backend and the mark tables use it. */
function shown(value: number | null): string {
    return value === null ? "" : String(roundPoints(value));
}

function inRange(value: number): boolean {
    return value >= props.min && (props.max === undefined || value <= props.max);
}

function clamp(value: number): number {
    return Math.min(Math.max(value, props.min), props.max ?? Infinity);
}

const text = ref<string>(shown(model.value));
/** While the field has the focus, the text stays as typed. */
const focused = ref<boolean>(false);

// A value set from outside replaces the text, unless someone is typing in it.
watch(model, (value) => {
    if (!focused.value) {
        text.value = shown(value);
    }
});

// While typing: every valid value right away; anything else waits for leaving the field.
watch(text, (typed) => {
    const value: number | null | undefined = parsePoints(typed);
    if (value !== undefined && (value === null || inRange(value)) && value !== model.value) {
        model.value = value;
    }
});

/** On leaving the field: keep the nearest valid value and show it tidied up. */
async function tidy(): Promise<void> {
    focused.value = false;
    const value: number | null | undefined = parsePoints(text.value);
    if (value !== undefined) {
        model.value = value === null ? null : clamp(value);
        if (value !== null && !inRange(value)) {
            emit("adjusted");
        }
    }
    await nextTick(); // the page may adjust it, e.g. round a percentage
    text.value = shown(model.value);
}

function stepBy(direction: 1 | -1): void {
    const start: number = parsePoints(text.value) ?? model.value ?? props.min;
    const next: number = clamp(roundPoints(start + direction * props.step));
    model.value = next;
    text.value = shown(next);
}

const current = computed<number | null>(() => parsePoints(text.value) ?? model.value);
const atMin = computed<boolean>(() => current.value !== null && current.value <= props.min);
const atMax = computed<boolean>(
    () => current.value !== null && props.max !== undefined && current.value >= props.max,
);
</script>

<template>
    <UInput
        v-model="text"
        :placeholder="placeholder"
        :disabled="disabled"
        inputmode="decimal"
        autocomplete="off"
        class="w-36"
        :ui="{ base: 'text-center tabular-nums' }"
        @focus="focused = true"
        @blur="tidy"
        @keydown.up.prevent="stepBy(1)"
        @keydown.down.prevent="stepBy(-1)"
    >
        <template #leading>
            <UButton
                variant="link"
                icon="i-lucide-minus"
                :disabled="disabled || atMin"
                :aria-label="t('common.decrease')"
                tabindex="-1"
                @click="stepBy(-1)"
            />
        </template>
        <template #trailing>
            <UButton
                variant="link"
                icon="i-lucide-plus"
                :disabled="disabled || atMax"
                :aria-label="t('common.increase')"
                tabindex="-1"
                @click="stepBy(1)"
            />
        </template>
    </UInput>
</template>
