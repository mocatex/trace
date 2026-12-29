<script setup lang="ts">
/**
 * The last day to contest exercises, when releasing the reports or later. It's optional: closes
 * with `{ deadline: null }` if the field is left empty, with nothing if cancelled.
 */
import { today, getLocalTimeZone } from "@internationalized/date";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import DateInput from "@/components/DateInput.vue";

const props = defineProps<{
    title: string;
    description: string;
    confirmLabel: string;
    /** The deadline so far, as "2027-01-15". */
    deadline: string | null;
}>();
const emit = defineEmits<{ close: [chosen?: { deadline: string | null }] }>();

const { t } = useI18n();

const day = ref<string>(props.deadline ?? "");
/** The field holds something that isn't a date (yet). */
const unreadable = ref<boolean>(false);
const problem = computed<string | undefined>(() => {
    if (unreadable.value) {
        return t("reports.deadlineUnreadable");
    }
    return day.value !== "" && day.value < today(getLocalTimeZone()).toString()
        ? t("reports.deadlinePast")
        : undefined;
});

function confirm(): void {
    if (problem.value === undefined) {
        emit("close", { deadline: day.value === "" ? null : day.value });
    }
}
</script>

<template>
    <UModal
        :title="title"
        :description="description"
        :close="{ onClick: () => emit('close') }"
        :ui="{ footer: 'justify-end' }"
    >
        <template #body>
            <form id="deadline-form" @submit.prevent="confirm">
                <UFormField
                    :label="t('reports.deadline')"
                    :hint="t('common.optional')"
                    :help="t('reports.deadlineHelp')"
                    :error="problem"
                >
                    <DateInput v-model="day" v-model:unreadable="unreadable" data-deadline />
                </UFormField>
            </form>
        </template>
        <template #footer>
            <UButton
                color="neutral"
                variant="ghost"
                :label="t('common.cancel')"
                @click="emit('close')"
            />
            <UButton
                type="submit"
                form="deadline-form"
                :label="confirmLabel"
                :disabled="problem !== undefined"
                data-confirm-deadline
            />
        </template>
    </UModal>
</template>
