<script setup lang="ts">
/**
 * A date field that always shows "22.12.2026", whatever the browser's language (the
 * browser's own date field follows the browser). Type it ("22.12.26" and "22.12.2026" both
 * work; it's tidied up on leaving the field) or pick it from the calendar.
 * `v-model` is the date as the API sends it ("2026-12-22"), or "" while the text is empty
 * or no date, so forms can tell it's missing.
 */
import { parseDate, type DateValue } from "@internationalized/date";
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import { formatDate, parseDateText } from "@/format";

defineProps<{ disabled?: boolean }>();
const model = defineModel<string>({ required: true });
/** The text is no date (yet); for forms where the date is optional. */
const unreadable = defineModel<boolean>("unreadable", { default: false });

const { t, locale } = useI18n();

function shown(isoDate: string): string {
    return isoDate === "" ? "" : formatDate(isoDate, "numeric", locale.value);
}

const text = ref<string>(shown(model.value));
const invalid = ref<boolean>(false);
const calendarOpen = ref<boolean>(false);

// A date set from outside (or by the calendar) replaces the text. The field's own changes
// (below) always match the text, also "" for "no date yet", so they keep what was typed.
watch(model, (isoDate) => {
    if ((parseDateText(text.value) ?? "") !== isoDate) {
        text.value = shown(isoDate);
        invalid.value = false;
    }
});

// While typing: the date as soon as the text is one; "" otherwise.
watch(text, (typed) => {
    const isoDate: string | undefined = parseDateText(typed);
    model.value = isoDate ?? "";
    unreadable.value = typed.trim() !== "" && isoDate === undefined;
});

/** On leaving the field: tidy up a date ("22.12.26" → "22.12.2026"), mark anything else. */
function tidy(): void {
    const isoDate: string | undefined = parseDateText(text.value);
    invalid.value = text.value.trim() !== "" && isoDate === undefined;
    if (isoDate !== undefined) {
        text.value = shown(isoDate);
    }
}

const calendarValue = computed<DateValue | undefined>({
    get: () => (model.value === "" ? undefined : parseDate(model.value)),
    set: (date) => {
        model.value = date ? date.toString() : "";
        calendarOpen.value = false;
    },
});
/** Month and weekday names in the calendar follow the interface language. */
const calendarLocale = computed<string>(() => (locale.value === "de" ? "de-CH" : "en-GB"));
</script>

<template>
    <UInput
        v-model="text"
        :placeholder="t('common.datePlaceholder')"
        :disabled="disabled"
        :color="invalid ? 'error' : 'primary'"
        :highlight="invalid"
        inputmode="numeric"
        class="w-full"
        :ui="{ base: 'tabular-nums' }"
        @blur="tidy"
    >
        <template #trailing>
            <UPopover v-model:open="calendarOpen">
                <UButton
                    color="neutral"
                    variant="link"
                    size="sm"
                    icon="i-lucide-calendar"
                    class="px-0"
                    :disabled="disabled"
                    :aria-label="t('common.pickDate')"
                />
                <template #content>
                    <UCalendar v-model="calendarValue" :locale="calendarLocale" class="p-2" />
                </template>
            </UPopover>
        </template>
    </UInput>
</template>
