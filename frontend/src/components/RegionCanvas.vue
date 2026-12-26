<script setup lang="ts">
/**
 * One page of a copy with its regions over it, as ordinary elements placed in fractions of the
 * page (no canvas library). Where editable: drag on the page to draw a region, drag a region to
 * move it, drag a handle of the selected region to resize it. Each drag ends in one event; the
 * page shows it at once, the parent saves it.
 *
 * The default slot is placed over the page too, e.g. the menu that asks what a new region is
 * for.
 */
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import type { ScanPage } from "@/api/scans";
import ScanPageImage from "@/components/ScanPageImage.vue";
import {
    bigEnough,
    HANDLES,
    moved,
    rectBetween,
    resized,
    pageFit,
    sameRect,
    type Handle,
    type Point,
    type Rect,
} from "@/regions";
import { shownRatio } from "@/scans";

export interface CanvasRegion {
    /** Unique on the page; regions not saved yet can't be dragged. */
    key: string;
    saved: boolean;
    rect: Rect;
    color: string;
    /** Shown in its corner, e.g. "2a" or "2a · 1/2". */
    label: string;
    /** Read aloud, e.g. "Exercise 2a, part 1 of 2". */
    description: string;
    /** A mask and the name box are hidden from the AI: striped, the name box lighter. */
    kind: "answer" | "mask" | "name";
    /** A copy's own region (only this copy): a double border and a pin in its label. */
    own?: boolean;
}

const props = defineProps<{
    page: ScanPage;
    regions: CanvasRegion[];
    /** The key of the selected region; it shows its handles. */
    selected: string | null;
    /** Added around every region when it's cut (fractions of the page); shown dashed. */
    margin: { x: number; y: number };
    editable: boolean;
    /** A region just drawn, waiting to be told what it's for. */
    draft: Rect | null;
    /** Something is picked to draw: a drag that starts on a region (other than the selected
     * one) draws over it instead of moving it; a click still selects it. */
    drawOver?: boolean;
    alt: string;
    /** As tall as the page may be shown (a CSS length); it's never wider than its column. */
    height: string;
}>();
const emit = defineEmits<{
    select: [key: string | null];
    /** A new region was drawn. */
    draw: [rect: Rect];
    /** A region was moved or resized. */
    change: [key: string, rect: Rect];
}>();
defineSlots<{ default(): unknown }>();
const { t } = useI18n();

type Drag =
    /** `on`: the region the drag started on; a click there (no drag) selects it. */
    | { mode: "draw"; start: Point; now: Point; on: string | null }
    | { mode: "move"; key: string; rect: Rect; start: Point; now: Point }
    | { mode: "resize"; key: string; rect: Rect; handle: Handle; now: Point };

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

/** Where a dragged region is now. */
function dragged(current: Drag): Rect | null {
    switch (current.mode) {
        case "draw":
            return rectBetween(current.start, current.now);
        case "move":
            return moved(
                current.rect,
                current.now.x - current.start.x,
                current.now.y - current.start.y,
            );
        case "resize":
            return resized(current.rect, current.handle, current.now);
    }
}

/** The regions as shown: the one being dragged where it is now. */
const shown = computed<CanvasRegion[]>(() => {
    const current: Drag | null = drag.value;
    if (current === null || current.mode === "draw") {
        return props.regions;
    }
    const rect: Rect | null = dragged(current);
    return props.regions.map((region) =>
        region.key === current.key && rect ? { ...region, rect } : region,
    );
});

/** The rectangle being drawn, or the draft waiting for the menu. */
const drawing = computed<Rect | null>(() =>
    drag.value?.mode === "draw" ? dragged(drag.value) : props.draft,
);

function start(event: PointerEvent, next: Drag): void {
    if (event.button !== 0 || !props.editable) {
        return;
    }
    event.preventDefault(); // no text selection or image dragging
    box.value?.setPointerCapture(event.pointerId);
    drag.value = next;
}

function onPagePointerdown(event: PointerEvent, on: string | null = null): void {
    const point: Point = pointOf(event);
    start(event, { mode: "draw", start: point, now: point, on });
}

function onRegionPointerdown(event: PointerEvent, region: CanvasRegion): void {
    event.stopPropagation();
    if (props.drawOver && region.key !== props.selected) {
        onPagePointerdown(event, region.saved ? region.key : null);
        return;
    }
    if (!region.saved || event.button !== 0) {
        return;
    }
    emit("select", region.key);
    const point: Point = pointOf(event);
    start(event, { mode: "move", key: region.key, rect: region.rect, start: point, now: point });
}

function onHandlePointerdown(event: PointerEvent, region: CanvasRegion, handle: Handle): void {
    event.stopPropagation();
    start(event, {
        mode: "resize",
        key: region.key,
        rect: region.rect,
        handle,
        now: pointOf(event),
    });
}

function onPointermove(event: PointerEvent): void {
    if (drag.value) {
        drag.value = { ...drag.value, now: pointOf(event) };
    }
}

function onPointerup(event: PointerEvent): void {
    const current: Drag | null = drag.value;
    if (current === null) {
        return;
    }
    drag.value = { ...current, now: pointOf(event) };
    const rect: Rect | null = dragged(drag.value);
    drag.value = null;
    if (rect === null) {
        return;
    }
    if (current.mode === "draw") {
        if (bigEnough(rect)) {
            emit("draw", rect);
        } else {
            emit("select", current.on); // a click: on a region selects it, on the page none
        }
    } else if (!sameRect(rect, current.rect)) {
        emit("change", current.key, rect);
    }
}

function onPointercancel(): void {
    drag.value = null;
}

// ---- Looks ----

function percent(value: number): string {
    return `${String(value * 100)}%`;
}

function placed(rect: Rect): Record<string, string> {
    return {
        left: percent(rect.x),
        top: percent(rect.y),
        width: percent(rect.width),
        height: percent(rect.height),
    };
}

/** The margin around a region, cut to the page as the cut is: an answer gets a little more
 * room, a mask covers a little more. */
function withMargin(rect: Rect): Record<string, string> {
    const left: number = Math.max(rect.x - props.margin.x, 0);
    const top: number = Math.max(rect.y - props.margin.y, 0);
    const right: number = Math.min(rect.x + rect.width + props.margin.x, 1);
    const bottom: number = Math.min(rect.y + rect.height + props.margin.y, 1);
    return placed({ x: left, y: top, width: right - left, height: bottom - top });
}

const HIDDEN_LOOK: Partial<Record<CanvasRegion["kind"], string>> = {
    mask: "repeating-linear-gradient(135deg, rgb(23 23 23 / 0.75) 0 6px, rgb(23 23 23 / 0.55) 6px 12px)",
    name: "repeating-linear-gradient(135deg, rgb(71 85 105 / 0.35) 0 6px, rgb(71 85 105 / 0.15) 6px 12px)",
};

function regionStyle(region: CanvasRegion): Record<string, string> {
    return {
        ...placed(region.rect),
        borderColor: region.color,
        // Striped: what's under it is never seen by the AI. A mask is dark; the name box is
        // lighter, so the teacher still sees the name inside it.
        background: HIDDEN_LOOK[region.kind] ?? `${region.color}1f`,
    };
}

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
</script>

<template>
    <div
        ref="box"
        class="relative touch-none select-none"
        :class="editable ? 'cursor-crosshair' : ''"
        :style="pageFit(shownRatio(page), height)"
        data-region-canvas
        @pointerdown="onPagePointerdown"
        @pointermove="onPointermove"
        @pointerup="onPointerup"
        @pointercancel="onPointercancel"
    >
        <ScanPageImage :page="page" full :alt="alt" class="w-full shadow-md ring-1 ring-default" />

        <div
            v-for="region in shown"
            :key="`margin-${region.key}`"
            class="pointer-events-none absolute border border-dashed opacity-60"
            :style="{ ...withMargin(region.rect), borderColor: region.color }"
        />

        <div
            v-for="region in shown"
            :key="region.key"
            role="button"
            :tabindex="region.saved ? 0 : -1"
            :aria-label="region.description"
            :aria-pressed="selected === region.key"
            class="absolute outline-none focus-visible:ring-2 focus-visible:ring-primary"
            :class="[
                region.own ? 'border-4 border-double' : 'border-2',
                region.saved && editable ? 'cursor-move' : '',
                region.saved ? '' : 'opacity-60',
                selected === region.key ? 'z-10 shadow-lg' : '',
            ]"
            :style="regionStyle(region)"
            :data-region="region.key"
            @pointerdown="onRegionPointerdown($event, region)"
            @focus="region.saved && emit('select', region.key)"
        >
            <span
                class="pointer-events-none absolute top-0 left-0 inline-flex items-center gap-1 rounded-br-md px-1.5 py-0.5 text-xs leading-none font-semibold whitespace-nowrap text-white"
                :style="{ background: region.color }"
            >
                <UIcon
                    v-if="region.kind !== 'answer'"
                    :name="region.kind === 'name' ? 'i-lucide-id-card' : 'i-lucide-eye-off'"
                    class="size-3 shrink-0"
                />
                <UIcon v-if="region.own" name="i-lucide-pin" class="size-3 shrink-0" data-own />
                {{ region.label }}
            </span>
            <template v-if="editable && selected === region.key && region.saved">
                <span
                    v-for="handle in HANDLES"
                    :key="handle"
                    class="absolute size-3 -translate-1/2 rounded-sm border-2 bg-white"
                    :class="HANDLE_PLACE[handle]"
                    :style="{ borderColor: region.color }"
                    :data-handle="handle"
                    :aria-label="t(`regions.handles.${handle}`)"
                    @pointerdown="onHandlePointerdown($event, region, handle)"
                />
            </template>
        </div>

        <div
            v-if="drawing"
            class="pointer-events-none absolute border-2 border-dashed border-primary bg-primary/10"
            :style="placed(drawing)"
            data-drawing
        />

        <slot />
    </div>
</template>
