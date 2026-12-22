<script setup lang="ts">
/**
 * A date field that always shows "22.12.2026", whatever the browser's language (the
 * browser's own date field follows the browser). Type the parts or pick from the calendar.
 * `v-model` is the date as the API sends it: "2026-12-22".
 */
import { parseDate, type DateValue } from "@internationalized/date";
import { computed, useTemplateRef } from "vue";
import { useI18n } from "vue-i18n";

const model = defineModel<string>({ required: true });

const { t, locale } = useI18n();
const field = useTemplateRef("field");

/** "2026-12-22" ↔ the date object the field works with; an unfinished date gives "". */
const value = computed<DateValue | undefined>({
    get: () => (model.value === "" ? undefined : parseDate(model.value)),
    set: (date) => {
        model.value = date ? date.toString() : "";
    },
});
/** Month and weekday names in the calendar follow the interface language. */
const calendarLocale = computed<string>(() => (locale.value === "de" ? "de-CH" : "en-GB"));
</script>

<template>
    <UInputDate ref="field" v-model="value" locale="de-CH" class="w-full">
        <template #trailing>
            <UPopover :reference="field?.inputsRef[3]?.$el">
                <UButton
                    color="neutral"
                    variant="link"
                    size="sm"
                    icon="i-lucide-calendar"
                    class="px-0"
                    :aria-label="t('common.pickDate')"
                />
                <template #content>
                    <UCalendar v-model="value" :locale="calendarLocale" class="p-2" />
                </template>
            </UPopover>
        </template>
    </UInputDate>
</template>
