<script setup lang="ts">
/**
 * The steps of an exam in one row: round markers joined by a line, each with its name below.
 * Done steps show a soft emerald check, the current one is filled emerald, later ones are
 * grey. Every step is a link; the page shown is marked with a short line under its name.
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

defineProps<{ items: StepItem[]; shown: StepKey | undefined }>();

const { t } = useI18n();

const MARKER: Record<StepState, string> = {
    done: "bg-primary/15 text-primary",
    current: "bg-primary text-inverted ring-4 ring-primary/20",
    later: "bg-elevated text-dimmed ring-1 ring-(--ui-border) ring-inset",
};

const LABEL: Record<StepState, string> = {
    done: "text-toned",
    current: "font-semibold text-highlighted",
    later: "text-dimmed",
};
</script>

<template>
    <nav :aria-label="t('steps.label')">
        <ol class="flex items-start">
            <li v-for="(item, index) in items" :key="item.key" class="relative flex-1">
                <!-- The line to the next step, from one marker's edge to the next one's. -->
                <span
                    v-if="index < items.length - 1"
                    aria-hidden="true"
                    :class="[
                        'absolute top-[1.125rem] right-[calc(-50%+1.75rem)] left-[calc(50%+1.75rem)] h-0.5 rounded-full',
                        item.state === 'done' ? 'bg-primary/60' : 'bg-(--ui-border)',
                    ]"
                />
                <RouterLink
                    :to="item.to"
                    :aria-current="item.key === shown ? 'step' : undefined"
                    class="group flex flex-col items-center gap-1.5 rounded-lg px-1 pb-1 text-center outline-primary focus-visible:outline-2"
                >
                    <span
                        :class="[
                            'flex size-9 items-center justify-center rounded-full transition-colors',
                            MARKER[item.state],
                        ]"
                    >
                        <UIcon
                            :name="item.state === 'done' ? 'i-lucide-check' : item.icon"
                            class="size-[1.125rem]"
                        />
                    </span>
                    <span
                        :class="[
                            'text-sm leading-tight group-hover:text-highlighted',
                            item.key === shown
                                ? 'font-semibold text-highlighted'
                                : LABEL[item.state],
                        ]"
                    >
                        {{ item.label }}
                    </span>
                    <span
                        aria-hidden="true"
                        :class="[
                            'h-0.5 w-6 rounded-full',
                            item.key === shown ? 'bg-primary' : 'bg-transparent',
                        ]"
                    />
                </RouterLink>
            </li>
        </ol>
    </nav>
</template>
