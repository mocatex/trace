<script setup lang="ts">
/** An exam's weight in the gradebook's heading ("× 2"); a click opens a small field for it. */
import { ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import PointsInput from "@/components/PointsInput.vue";
import { useFormat } from "@/composables/useFormat";

const props = defineProps<{ weight: number; exam: string; readOnly: boolean }>();
const emit = defineEmits<{ change: [weight: number] }>();

const { t } = useI18n();
const format = useFormat();

const open = ref<boolean>(false);
const typed = ref<number | null>(props.weight);
watch(open, () => {
    typed.value = props.weight;
});

function save(): void {
    if (typed.value !== null && typed.value !== props.weight) {
        emit("change", typed.value);
    }
    open.value = false;
}
</script>

<template>
    <span v-if="readOnly" class="text-xs font-normal text-muted"
        >× {{ format.points(weight) }}</span
    >
    <UPopover v-else v-model:open="open">
        <UButton
            color="neutral"
            variant="ghost"
            size="xs"
            :label="`× ${format.points(weight)}`"
            :aria-label="t('gradebook.weightOf', { exam, weight: format.points(weight) })"
            :title="t('gradebook.changeWeight')"
            data-weight
        />
        <template #content>
            <form class="flex w-64 flex-col gap-3 p-4" data-weight-form @submit.prevent="save">
                <UFormField :label="t('gradebook.weight')" :help="t('gradebook.weightHelp')">
                    <PointsInput v-model="typed" :step="0.5" :max="100" class="w-full" />
                </UFormField>
                <UButton
                    type="submit"
                    class="self-end"
                    size="sm"
                    :label="t('common.save')"
                    :disabled="typed === null"
                />
            </form>
        </template>
    </UPopover>
</template>
