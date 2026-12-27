<script setup lang="ts">
/**
 * One copy's student: type a few letters of the first or last name, in any order, with a typo
 * if need be (studentSearch.ts); Enter takes the highlighted student, the best fit. Students
 * who left come last; a student who has another copy says which, and picking them moves them
 * here.
 *
 * With a `suggestion` (the name reader's guess, not sure enough to fill in) the empty picker
 * shows it in yellow, and Enter takes it unless something was typed or highlighted.
 */
import { computed, ref, useTemplateRef } from "vue";
import { useI18n } from "vue-i18n";

import type { StudentOption } from "@/matching";
import { searchStudents } from "@/studentSearch";

const props = defineProps<{
    options: StudentOption[];
    modelValue: number | null;
    /** The name reader's guess for an empty picker. */
    suggestion?: { id: number; label: string } | null;
    /** Filled in by the name reader: shown with a sparkle until changed. */
    byReader?: boolean;
    /** What the name reader read, for a student it filled in: the sparkle's tooltip. */
    readAs?: string | null;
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

/** What's typed in the field; the list shows the students that fit it, best first. */
const typed = ref<string>("");
const shown = computed<StudentOption[]>(() => searchStudents(props.options, typed.value));

const offered = computed<{ id: number; label: string } | null>(() =>
    props.modelValue === null ? (props.suggestion ?? null) : null,
);

/** An arrow key moved the highlight since the field got focus: Enter takes that one. */
const moved = ref<boolean>(false);

function onKeydown(event: KeyboardEvent): void {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        moved.value = true;
        return;
    }
    if (event.key !== "Enter" || offered.value === null || typed.value !== "" || moved.value) {
        return;
    }
    event.preventDefault();
    event.stopPropagation();
    emit("pick", offered.value.id);
}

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
        v-model:search-term="typed"
        :items="shown"
        value-key="value"
        ignore-filter
        :disabled="disabled"
        :placeholder="
            offered ? t('matching.suggested', { name: offered.label }) : t('matching.pick')
        "
        :aria-label="label"
        :icon="byReader ? 'i-lucide-sparkles' : 'i-lucide-user-round'"
        :color="offered ? 'warning' : 'primary'"
        :highlight="offered !== null"
        class="w-full"
        :ui="{
            content: 'min-w-72',
            base: offered ? 'placeholder:text-warning' : undefined,
            leadingIcon: byReader ? 'text-primary' : undefined,
        }"
        data-picker
        :data-suggested="offered?.id"
        @keydown.capture="onKeydown"
        @focusin="moved = false"
    >
        <template v-if="byReader && readAs" #leading="{ ui }">
            <UTooltip :text="t('matching.readBy', { text: readAs })">
                <UIcon
                    name="i-lucide-sparkles"
                    role="img"
                    :aria-label="t('matching.readBy', { text: readAs })"
                    :class="ui.leadingIcon?.({ class: 'text-primary' })"
                    data-read-by
                />
            </UTooltip>
        </template>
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
