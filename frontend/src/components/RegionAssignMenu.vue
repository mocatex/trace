<script setup lang="ts">
/**
 * What a region is for: one of the form's exercises, or a mask. Opens with the suggestion
 * highlighted, so Enter (or the button) takes it; the arrow keys or a click choose another;
 * Escape cancels.
 */
import { onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import { sameTarget, type Target } from "@/regions";

export interface AssignOption {
    target: Target;
    label: string;
    /** The exercise's title or the start of its task; for the mask, what it's for. */
    detail: string;
    color: string;
    /** It has no region yet. */
    missing: boolean;
}

const props = defineProps<{
    options: AssignOption[];
    suggested: Target;
    /** The region exists already: its exercise is changed. */
    existing: boolean;
}>();
const emit = defineEmits<{ choose: [target: Target]; cancel: [] }>();
const { t } = useI18n();

const list = ref<HTMLElement | null>(null);
const active = ref<number>(
    Math.max(
        props.options.findIndex((option) => sameTarget(option.target, props.suggested)),
        0,
    ),
);

onMounted(() => {
    list.value?.focus({ preventScroll: true });
});

function choose(index: number): void {
    const option: AssignOption | undefined = props.options[index];
    if (option) {
        emit("choose", option.target);
    }
}

function onKeydown(event: KeyboardEvent): void {
    const n: number = props.options.length;
    if (event.key === "ArrowDown") {
        active.value = (active.value + 1) % n;
    } else if (event.key === "ArrowUp") {
        active.value = (active.value - 1 + n) % n;
    } else if (event.key === "Enter") {
        choose(active.value);
    } else if (event.key === "Escape") {
        emit("cancel");
    } else {
        return;
    }
    event.preventDefault();
    event.stopPropagation();
}
</script>

<template>
    <div
        class="flex w-64 cursor-default flex-col gap-2 rounded-lg bg-default p-2 shadow-xl ring-1 ring-default"
        data-assign-menu
        @pointerdown.stop
    >
        <p class="px-1.5 pt-0.5 text-xs font-medium text-muted">
            {{ existing ? t("regions.assignAgain") : t("regions.assignTitle") }}
        </p>
        <ul
            ref="list"
            role="listbox"
            tabindex="-1"
            :aria-label="existing ? t('regions.assignAgain') : t('regions.assignTitle')"
            :aria-activedescendant="`assign-option-${String(active)}`"
            class="flex max-h-72 flex-col overflow-y-auto outline-none"
            @keydown="onKeydown"
        >
            <li
                v-for="(option, index) in options"
                :id="`assign-option-${String(index)}`"
                :key="index"
                role="option"
                :aria-selected="index === active"
                class="flex cursor-pointer items-center gap-2 rounded-md px-1.5 py-1.5 text-sm"
                :class="index === active ? 'bg-elevated text-highlighted' : 'text-toned'"
                @pointerenter="active = index"
                @click="choose(index)"
            >
                <span
                    class="size-3 shrink-0 rounded-sm ring-1 ring-accented"
                    :style="{ background: option.color }"
                />
                <span class="shrink-0 font-semibold">{{ option.label }}</span>
                <span class="min-w-0 truncate text-muted">{{ option.detail }}</span>
                <UIcon
                    v-if="option.missing"
                    name="i-lucide-circle-dashed"
                    class="ms-auto size-3.5 shrink-0 text-warning"
                    :aria-label="t('regions.noRegion')"
                />
            </li>
        </ul>
        <div class="flex items-center justify-end gap-1.5 border-t border-default pt-2">
            <UButton
                color="neutral"
                variant="ghost"
                size="xs"
                :label="t('common.cancel')"
                @click="emit('cancel')"
            />
            <UButton size="xs" :label="t('regions.use')" @click="choose(active)">
                <template #trailing>
                    <UKbd value="enter" size="sm" />
                </template>
            </UButton>
        </div>
    </div>
</template>
