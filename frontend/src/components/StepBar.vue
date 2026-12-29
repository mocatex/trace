<script setup lang="ts">
/**
 * The steps of an exam in one row: round markers joined by a line, each with its name below.
 * Every step is a link. The page shown is the filled one, in a soft box like a selected tab.
 * Done steps have a check; the step where the work goes on is outlined and says so, unless
 * it's the page shown.
 */
import { useI18n } from "vue-i18n";

import type { StepKey, StepState } from "@/examSteps";

export interface StepItem {
    key: StepKey;
    label: string;
    icon: string;
    state: StepState;
    to: string;
}

const props = defineProps<{ items: StepItem[]; shown: StepKey | undefined }>();

const { t } = useI18n();

const MARKER: Record<StepState, string> = {
    done: "bg-primary/15 text-primary",
    current: "bg-default text-primary ring-2 ring-primary ring-inset",
    later: "bg-elevated text-dimmed ring-1 ring-(--ui-border) ring-inset",
};

const LABEL: Record<StepState, string> = {
    done: "text-toned",
    current: "text-toned",
    later: "text-dimmed",
};

function isShown(item: StepItem): boolean {
    return item.key === props.shown;
}
</script>

<template>
    <nav :aria-label="t('steps.label')">
        <ol class="flex items-start">
            <li
                v-for="(item, index) in items"
                :key="item.key"
                class="relative flex flex-1 flex-col items-center gap-1"
                :data-state="item.state"
            >
                <!-- The line to the next step, from one marker's edge to the next one's. -->
                <span
                    v-if="index < items.length - 1"
                    aria-hidden="true"
                    :class="[
                        'absolute top-[1.625rem] right-[calc(-50%+1.75rem)] left-[calc(50%+1.75rem)] h-0.5 rounded-full',
                        item.state === 'done' ? 'bg-primary/60' : 'bg-(--ui-border)',
                    ]"
                />
                <RouterLink
                    :to="item.to"
                    :aria-current="isShown(item) ? 'step' : undefined"
                    :class="[
                        'group flex min-w-24 flex-col items-center gap-1.5 rounded-xl px-3 py-2 text-center outline-primary transition-colors focus-visible:outline-2',
                        isShown(item) ? 'bg-primary/10' : 'hover:bg-elevated/60',
                    ]"
                >
                    <span
                        :class="[
                            'flex size-9 items-center justify-center rounded-full transition-colors',
                            isShown(item) ? 'bg-primary text-inverted' : MARKER[item.state],
                        ]"
                    >
                        <UIcon
                            :name="
                                item.state === 'done' && !isShown(item)
                                    ? 'i-lucide-check'
                                    : item.icon
                            "
                            class="size-[1.125rem]"
                        />
                    </span>
                    <span
                        :class="[
                            'text-sm leading-tight group-hover:text-highlighted',
                            isShown(item) ? 'font-semibold text-highlighted' : LABEL[item.state],
                        ]"
                    >
                        {{ item.label }}
                    </span>
                </RouterLink>
                <!-- Its line is always there, so the page below doesn't move between steps. -->
                <div class="h-4 text-xs leading-4 font-medium">
                    <RouterLink
                        v-if="item.state === 'current' && !isShown(item)"
                        :to="item.to"
                        class="rounded-sm text-primary outline-primary hover:underline focus-visible:outline-2"
                    >
                        {{ t("steps.continueHere") }}
                    </RouterLink>
                </div>
            </li>
        </ol>
    </nav>
</template>
