<script setup lang="ts">
/**
 * One scanned page, large, with the pages before and after it (buttons, or the arrow keys).
 * `pages` gives all pages of the strip in order, each with its title ("Copy 3 · Page 2 of 3")
 * and where it comes from ("messy.pdf, page 14"); it's read again after every change, so a
 * page turned here turns at once.
 *
 * With `actions` (while the scans can be changed), the page can be turned (R, Shift+R) and set
 * aside or brought back (Backspace) here too, and Cmd/Ctrl+Z undoes the last change.
 */
import { useEventListener } from "@vueuse/core";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import type { ScanPage } from "@/api/scans";
import ScanPageImage from "@/components/ScanPageImage.vue";
import { shownRatio } from "@/scans";

export interface ViewerPage {
    page: ScanPage;
    title: string;
    description: string;
}

/** What the large view can change; left out, it only shows. */
export interface ViewerActions {
    turn: (pageId: number, degrees: number) => void;
    /** Set aside, or bring back a page that is set aside. */
    toggleAside: (pageId: number) => void;
    undo: () => void;
}

const props = defineProps<{
    pages: () => ViewerPage[];
    /** The page to show first. */
    startId: number;
    actions?: ViewerActions;
}>();
const emit = defineEmits<{ close: [] }>();
const { t } = useI18n();

const all = computed<ViewerPage[]>(() => props.pages());
const currentId = ref<number>(props.startId);
/** Where the page shown was: if it leaves the list (set aside while those are hidden), the
 * page now at that place is shown. */
const lastIndex = ref<number>(
    Math.max(
        all.value.findIndex((item) => item.page.id === props.startId),
        0,
    ),
);
const index = computed<number>(() => {
    const found: number = all.value.findIndex((item) => item.page.id === currentId.value);
    return found !== -1 ? found : Math.max(Math.min(lastIndex.value, all.value.length - 1), 0);
});
const current = computed<ViewerPage | undefined>(() => all.value[index.value]);

function show(at: number): void {
    const next: ViewerPage | undefined = all.value[Math.min(Math.max(at, 0), all.value.length - 1)];
    if (next) {
        currentId.value = next.page.id;
        lastIndex.value = all.value.indexOf(next);
    }
}

function go(by: -1 | 1): void {
    show(index.value + by);
}

function turn(degrees: number): void {
    if (current.value) {
        props.actions?.turn(current.value.page.id, degrees);
    }
}

function toggleAside(): void {
    if (current.value) {
        show(index.value); // remember the place, in case the page leaves the list
        props.actions?.toggleAside(current.value.page.id);
    }
}

useEventListener(document, "keydown", (event: KeyboardEvent) => {
    const withCmd: boolean = event.metaKey || event.ctrlKey;
    const key: string = event.key.toLowerCase();
    if (event.key === "ArrowLeft") {
        go(-1);
    } else if (event.key === "ArrowRight") {
        go(1);
    } else if (props.actions && key === "r" && !withCmd && !event.altKey) {
        turn(event.shiftKey ? -90 : 90);
    } else if (props.actions && (event.key === "Backspace" || event.key === "Delete")) {
        toggleAside();
    } else if (props.actions && key === "z" && withCmd && !event.shiftKey) {
        props.actions.undo();
    } else {
        return;
    }
    event.preventDefault();
});

/** As wide as the dialog allows, but never taller than 70 % of the window. */
const boxWidth = computed<string>(() => {
    if (!current.value) {
        return "100%";
    }
    return `min(100%, calc(70vh * ${String(shownRatio(current.value.page))}))`;
});

const TURNS = [
    {
        degrees: -90,
        icon: "i-lucide-rotate-ccw",
        label: "scans.edit.turnLeft",
        kbds: ["shift", "r"],
    },
    { degrees: 90, icon: "i-lucide-rotate-cw", label: "scans.edit.turnRight", kbds: ["r"] },
    { degrees: 180, icon: "i-lucide-refresh-cw", label: "scans.edit.turnAround", kbds: [] },
] as const;
</script>

<template>
    <UModal
        :title="current?.title ?? ''"
        :description="current?.description"
        :close="{ onClick: () => emit('close') }"
        :ui="{ content: 'sm:max-w-5xl' }"
    >
        <template #body>
            <div v-if="current" class="flex items-center gap-2">
                <UButton
                    icon="i-lucide-chevron-left"
                    color="neutral"
                    variant="ghost"
                    size="lg"
                    :aria-label="t('scans.viewer.previous')"
                    :disabled="index === 0"
                    @click="go(-1)"
                />
                <div class="flex min-w-0 flex-1 flex-col items-center gap-3">
                    <ScanPageImage
                        :key="current.page.id"
                        :page="current.page"
                        full
                        :alt="current.title"
                        class="rounded-md shadow-sm ring-1 ring-default"
                        :class="{ 'opacity-50 grayscale': current.page.set_aside }"
                        :style="{ width: boxWidth }"
                    />
                    <div class="flex flex-wrap items-center justify-center gap-2 text-sm">
                        <UBadge
                            v-if="current.page.set_aside"
                            icon="i-lucide-eye-off"
                            :label="
                                current.page.empty
                                    ? t('scans.strip.setAsideEmpty')
                                    : t('scans.strip.setAside')
                            "
                            color="neutral"
                            variant="soft"
                        />
                        <UBadge
                            v-if="current.page.auto_rotated"
                            icon="i-lucide-rotate-cw"
                            :label="t('scans.strip.turned')"
                            color="info"
                            variant="soft"
                        />
                        <span class="text-muted tabular-nums"
                            >{{ index + 1 }} / {{ all.length }}</span
                        >
                    </div>
                    <div
                        v-if="actions"
                        class="flex flex-wrap items-center justify-center gap-1 rounded-xl border border-default px-2 py-1"
                        data-viewer-actions
                    >
                        <UTooltip
                            v-for="turnAction in TURNS"
                            :key="turnAction.degrees"
                            :text="t(turnAction.label)"
                            :kbds="[...turnAction.kbds]"
                        >
                            <UButton
                                :icon="turnAction.icon"
                                color="neutral"
                                variant="ghost"
                                square
                                :aria-label="t(turnAction.label)"
                                :data-viewer-turn="turnAction.degrees"
                                @click="turn(turnAction.degrees)"
                            />
                        </UTooltip>
                        <USeparator orientation="vertical" class="mx-1 h-5" />
                        <UTooltip
                            :text="
                                current.page.set_aside
                                    ? t('scans.edit.bringBack')
                                    : t('scans.edit.setAsideAction')
                            "
                            :kbds="['backspace']"
                        >
                            <UButton
                                :icon="current.page.set_aside ? 'i-lucide-eye' : 'i-lucide-eye-off'"
                                :label="
                                    current.page.set_aside
                                        ? t('scans.edit.bringBack')
                                        : t('scans.edit.setAsideAction')
                                "
                                color="neutral"
                                variant="ghost"
                                data-viewer-aside
                                @click="toggleAside"
                            />
                        </UTooltip>
                    </div>
                </div>
                <UButton
                    icon="i-lucide-chevron-right"
                    color="neutral"
                    variant="ghost"
                    size="lg"
                    :aria-label="t('scans.viewer.next')"
                    :disabled="index === all.length - 1"
                    @click="go(1)"
                />
            </div>
        </template>
    </UModal>
</template>
