<script setup lang="ts">
/**
 * Cut an imported figure again: the page of the exam material it came from, with the area as
 * a rectangle. Drag it to move it, drag a handle to resize it, or drag on the page to draw a
 * new one; another page can be chosen when the figure is on a different one. Closes with the
 * page and area to cut ("Cut again"), or nothing.
 */
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import {
    fetchFigureSource,
    figureSourcePageUrl,
    type Figure,
    type FigureCut,
    type FigureSource,
    type PageArea,
} from "@/api/figures";
import { errorMessage } from "@/i18n";
import {
    bigEnough,
    HANDLES,
    moved,
    rectBetween,
    resized,
    sameRect,
    type Handle,
    type Point,
    type Rect,
} from "@/regions";

const props = defineProps<{ figure: Figure }>();
const emit = defineEmits<{ close: [cut?: FigureCut] }>();
const { t } = useI18n();

const source = ref<FigureSource>();
const failure = ref<string>();
const page = ref<number>(1);
const rect = ref<Rect>({ x: 0, y: 0, width: 1, height: 1 });

function rectOf(area: PageArea): Rect {
    return {
        x: area.left,
        y: area.top,
        width: area.right - area.left,
        height: area.bottom - area.top,
    };
}

function areaOf(value: Rect): PageArea {
    return {
        left: value.x,
        top: value.y,
        right: value.x + value.width,
        bottom: value.y + value.height,
    };
}

onMounted(async () => {
    try {
        source.value = await fetchFigureSource(props.figure.id);
        page.value = source.value.page;
        rect.value = rectOf(source.value.area);
    } catch (caught: unknown) {
        failure.value = errorMessage(caught);
    }
});

const changed = computed<boolean>(
    () =>
        source.value !== undefined &&
        (page.value !== source.value.page || !sameRect(rect.value, rectOf(source.value.area))),
);

// ---- Dragging: move, resize or draw ----

type Drag =
    | { mode: "draw"; start: Point; now: Point }
    | { mode: "move"; start: Point; now: Point; from: Rect }
    | { mode: "resize"; handle: Handle; now: Point; from: Rect };

const box = ref<HTMLElement | null>(null);
const drag = ref<Drag | null>(null);

function pointOf(event: PointerEvent): Point {
    const bounds: DOMRect | undefined = box.value?.getBoundingClientRect();
    if (!bounds || bounds.width === 0 || bounds.height === 0) {
        return { x: 0, y: 0 };
    }
    return {
        x: (event.clientX - bounds.left) / bounds.width,
        y: (event.clientY - bounds.top) / bounds.height,
    };
}

function dragged(current: Drag): Rect {
    switch (current.mode) {
        case "draw":
            return rectBetween(current.start, current.now);
        case "move":
            return moved(
                current.from,
                current.now.x - current.start.x,
                current.now.y - current.start.y,
            );
        case "resize":
            return resized(current.from, current.handle, current.now);
    }
}

/** The rectangle as shown: where it is being dragged to. */
const shown = computed<Rect>(() => (drag.value ? dragged(drag.value) : rect.value));

function start(event: PointerEvent, next: Drag): void {
    if (event.button !== 0) {
        return;
    }
    event.preventDefault();
    event.stopPropagation();
    box.value?.setPointerCapture(event.pointerId);
    drag.value = next;
}

function onPagePointerdown(event: PointerEvent): void {
    const point: Point = pointOf(event);
    start(event, { mode: "draw", start: point, now: point });
}

function onRectPointerdown(event: PointerEvent): void {
    const point: Point = pointOf(event);
    start(event, { mode: "move", start: point, now: point, from: rect.value });
}

function onHandlePointerdown(event: PointerEvent, handle: Handle): void {
    start(event, { mode: "resize", handle, now: pointOf(event), from: rect.value });
}

function onPointermove(event: PointerEvent): void {
    if (drag.value) {
        drag.value = { ...drag.value, now: pointOf(event) };
    }
}

function onPointerup(event: PointerEvent): void {
    if (!drag.value) {
        return;
    }
    const next: Rect = dragged({ ...drag.value, now: pointOf(event) });
    drag.value = null;
    if (bigEnough(next)) {
        rect.value = next; // a click on the page (no drag) keeps the rectangle
    }
}

// ---- Looks ----

function percent(value: number): string {
    return `${String(value * 100)}%`;
}

const placed = computed<Record<string, string>>(() => ({
    left: percent(shown.value.x),
    top: percent(shown.value.y),
    width: percent(shown.value.width),
    height: percent(shown.value.height),
}));

const HANDLE_PLACE: Record<Handle, string> = {
    n: "left-1/2 top-0 cursor-ns-resize",
    ne: "left-full top-0 cursor-nesw-resize",
    e: "left-full top-1/2 cursor-ew-resize",
    se: "left-full top-full cursor-nwse-resize",
    s: "left-1/2 top-full cursor-ns-resize",
    sw: "left-0 top-full cursor-nesw-resize",
    w: "left-0 top-1/2 cursor-ew-resize",
    nw: "left-0 top-0 cursor-nwse-resize",
};

function cut(): void {
    emit("close", { page: page.value, area: areaOf(rect.value) });
}
</script>

<template>
    <UModal
        :title="t('figures.recutTitle', { name: figure.name })"
        :description="t('figures.recutHint')"
        :close="{ onClick: () => emit('close') }"
        :ui="{ content: 'sm:max-w-4xl' }"
    >
        <template #body>
            <UAlert v-if="failure" color="error" variant="subtle" :title="failure" />
            <template v-else-if="source">
                <div
                    v-if="source.page_count > 1"
                    class="mb-3 flex items-center justify-center gap-2 text-sm"
                    data-pages
                >
                    <UButton
                        icon="i-lucide-chevron-left"
                        color="neutral"
                        variant="ghost"
                        size="sm"
                        :aria-label="t('figures.previousPage')"
                        :disabled="page <= 1"
                        @click="page--"
                    />
                    <span class="tabular-nums">
                        {{ t("figures.pageOf", { page, count: source.page_count }) }}
                    </span>
                    <UButton
                        icon="i-lucide-chevron-right"
                        color="neutral"
                        variant="ghost"
                        size="sm"
                        :aria-label="t('figures.nextPage')"
                        :disabled="page >= source.page_count"
                        @click="page++"
                    />
                </div>
                <div class="flex justify-center">
                    <div
                        ref="box"
                        class="relative w-fit cursor-crosshair touch-none select-none"
                        data-cut-page
                        @pointerdown="onPagePointerdown"
                        @pointermove="onPointermove"
                        @pointerup="onPointerup"
                        @pointercancel="drag = null"
                    >
                        <img
                            :src="figureSourcePageUrl(figure.id, page)"
                            :alt="t('figures.pageOf', { page, count: source.page_count })"
                            class="block max-h-[62vh] w-auto max-w-full shadow-md ring-1 ring-default"
                            draggable="false"
                        />
                        <div
                            class="absolute cursor-move border-2 border-primary bg-primary/10"
                            :style="placed"
                            data-cut-area
                            @pointerdown="onRectPointerdown"
                        >
                            <span
                                v-for="handle in HANDLES"
                                :key="handle"
                                class="absolute size-3 -translate-1/2 rounded-sm border-2 border-primary bg-white"
                                :class="HANDLE_PLACE[handle]"
                                :data-handle="handle"
                                @pointerdown="onHandlePointerdown($event, handle)"
                            />
                        </div>
                    </div>
                </div>
            </template>
            <div v-else class="grid h-64 place-items-center">
                <UIcon name="i-lucide-loader-circle" class="size-6 animate-spin text-muted" />
            </div>
        </template>
        <template #footer>
            <div class="flex w-full justify-end gap-2">
                <UButton
                    color="neutral"
                    variant="ghost"
                    :label="t('common.cancel')"
                    @click="emit('close')"
                />
                <UButton
                    icon="i-lucide-crop"
                    :label="t('figures.recut')"
                    :disabled="!changed"
                    data-recut
                    @click="cut"
                />
            </div>
        </template>
    </UModal>
</template>
