<script setup lang="ts">
/**
 * One copy's student: type a few letters of the first or last name (either way round, umlauts
 * as plain letters), Enter takes the highlighted student. Students who left come last; a
 * student who has another copy says which, and picking them moves them here.
 */
import { computed, useTemplateRef } from "vue";
import { useI18n } from "vue-i18n";

import type { StudentOption } from "@/matching";

const props = defineProps<{
    options: StudentOption[];
    modelValue: number | null;
    disabled?: boolean;
    /** Read aloud, e.g. "Student of copy 3". */
    label: string;
}>();
const emit = defineEmits<{ pick: [studentId: number] }>();
const { t } = useI18n();

const menu = useTemplateRef<{ inputRef: HTMLInputElement | undefined }>("menu");

const value = computed<number | undefined>({
    get: () => props.modelValue ?? undefined,
    set: (picked) => {
        if (picked !== undefined && picked !== props.modelValue) {
            emit("pick", picked);
        }
    },
});

defineExpose({
    focus: (): void => {
        menu.value?.inputRef?.focus();
    },
});
</script>

<template>
    <UInputMenu
        ref="menu"
        v-model="value"
        :items="options"
        value-key="value"
        :filter-fields="['label', 'alias']"
        :disabled="disabled"
        :placeholder="t('matching.pick')"
        :aria-label="label"
        icon="i-lucide-user-round"
        class="w-full"
        :ui="{ content: 'min-w-72' }"
        data-picker
    >
        <template #item-label="{ item }">
            <span :class="item.left ? 'text-muted' : undefined">{{ item.label }}</span>
        </template>
        <template #item-trailing="{ item }">
            <UBadge
                v-if="item.left"
                :label="t('matching.left')"
                color="neutral"
                variant="soft"
                size="sm"
            />
            <span v-else-if="item.elsewhere !== null" class="text-xs text-muted tabular-nums">
                {{ t("matching.onCopy", { n: item.elsewhere }) }}
            </span>
        </template>
    </UInputMenu>
</template>
