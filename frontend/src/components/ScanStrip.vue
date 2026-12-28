<script setup lang="ts">
/**
 * The page strip: all pages of the exam's scans in order, cut into copies. Each copy is a box
 * with its number (and variant); a copy without the printed number of pages is marked, as are
 * set-aside pages (greyed) and pages TRACE turned. Double-click (or Enter) opens a page large.
 *
 * With `editable`, the page that owns the strip (ScanStripEditor) can change it: a click
 * selects pages (Cmd/Ctrl and Shift for several), scissors between two pages of a copy start
 * a new copy there, the link button before a copy joins it with the copy before, and pages
 * are dragged to another place. Before a cut or a join, the strip shows what would change
 * (`preview`, or hovering the scissors or the link button).
 */
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import ScanPageImage from "@/components/ScanPageImage.vue";
import type { ClickKeys } from "@/composables/useSelection";
import { useStripHints } from "@/composables/useStripHints";
import {
    cutPreview,
    joinPreview,
    type StripGroup,
    type StripPage,
    type StripPreview,
    partlyGraded,
} from "@/scans";
import type { Side } from "@/stripEdits";

export type StripSize = "s" | "m" | "l";

const props = defineProps<{
    groups: StripGroup[];
    pagesPerCopy: number | null;
    /** Copies without the printed number of pages (the backend's warning): marked. */
    oddCopies: ReadonlySet<number>;
    /** The exam's variants by form id; empty for a class exam (no variant badges). */
    variants: Map<number, string>;
    /** Upload names by id, for the tooltip of a page. */
    uploadNames: Map<number, string>;
    size: StripSize;
    editable?: boolean;
    /** The selected pages' ids. */
    selected?: readonly number[];
    /** A cut or join to show, e.g. while the mouse is on its toolbar button. */
    preview?: StripPreview | null;
    /** Whether dropping the pages there would change anything (else no drop marker). */
    canDrop?: (ids: number[], targetId: number, side: Side) => boolean;
}>();
const emit = defineEmits<{
    open: [pageId: number];
    select: [pageId: number, keys: ClickKeys];
    /** Scissors: a new copy starts at this page. */
    cut: [pageId: number];
    /** The link button: this page's copy joins the copy before it. */
    join: [pageId: number];
    /** Pages dragged next to another page. */
    move: [ids: number[], targetId: number, side: Side];
}>();
const { t } = useI18n();
const showGraded = computed<boolean>(() =>
    partlyGraded(props.groups.flatMap((g) => (g.copy ? [g.copy] : []))),
);

/** Page width in px; "l" shows the full page image instead of the small one. */
const WIDTH: Record<StripSize, number> = { s: 84, m: 136, l: 220 };
const width = computed<string>(() => `${String(WIDTH[props.size])}px`);
const selectedIds = computed<Set<number>>(() => new Set(props.selected ?? []));

function mismatch(group: StripGroup): boolean {
    return group.copy !== null && props.oddCopies.has(group.copy.id);
}

function variantOf(group: StripGroup): string | null {
    if (props.variants.size === 0 || group.copy === null) {
        return null;
    }
    const formId: number | null = group.copy.form_id;
    return formId === null ? null : (props.variants.get(formId) ?? null);
}

function setAsideText(item: StripPage): string {
    return item.page.empty ? t("scans.strip.setAsideEmpty") : t("scans.strip.setAside");
}

function alt(group: StripGroup, item: StripPage): string {
    if (group.number === null || item.place === null) {
        return setAsideText(item);
    }
    return `${t("scans.strip.copy", { n: group.number })}, ${t("scans.strip.pageOf", { n: item.place, total: group.counted })}`;
}

/** The native tooltip: where the page comes from, and what TRACE did with it. */
function tooltip(item: StripPage): string {
    const lines: string[] = [
        t("scans.strip.pdfPage", {
            name: props.uploadNames.get(item.page.upload_id) ?? "",
            n: item.page.source_index + 1,
        }),
    ];
    if (item.page.set_aside) {
        lines.push(setAsideText(item));
    }
    if (item.page.auto_rotated) {
        lines.push(t("scans.strip.turned"));
    }
    lines.push(props.editable ? t("scans.edit.pageHint") : t("scans.strip.openHint"));
    return lines.join("\n");
}

// ---- Cutting and joining, and what they would do ----

/** Scissors before a page: it counts, and its copy has a page before it in this box. */
function canCut(group: StripGroup, index: number): boolean {
    return (
        props.editable &&
        group.pages[index]?.place !== null &&
        group.pages.slice(0, index).some((item) => item.place !== null)
    );
}

/** The link button before a box: it's the first box of a copy, and a copy comes before. */
function canJoin(index: number): boolean {
    const group: StripGroup | undefined = props.groups[index];
    const copyId: number | undefined = group?.copy?.id;
    return (
        props.editable &&
        copyId !== undefined &&
        (group?.number ?? 0) > 1 &&
        !props.groups.slice(0, index).some((other) => other.copy?.id === copyId)
    );
}

function firstCounted(group: StripGroup): number {
    return group.pages.find((item) => item.place !== null)?.page.id ?? 0;
}

/** Set while the mouse is on scissors or a link button. A click changes the strip, and the
 * button may go without the mouse ever leaving it: then the preview goes too. */
const hovered = ref<StripPreview | null>(null);
watch(
    () => props.groups,
    () => {
        hovered.value = null;
    },
);
const shown = computed<StripPreview | null>(() => props.preview ?? hovered.value);
const cutShown = computed(() =>
    shown.value?.kind === "cut" ? cutPreview(props.groups, shown.value.pageId) : null,
);
const joinShown = computed(() =>
    shown.value?.kind === "join" ? joinPreview(props.groups, shown.value.pageId) : null,
);

/** A page that would become part of the new copy: it moves a little away from the cut. */
function inNewCopy(group: StripGroup, item: StripPage): boolean {
    const cut = cutShown.value;
    return cut !== null && group.key === cut.key && item.place !== null && item.place >= cut.from;
}

/** A box of the two copies that would be joined. */
function inJoin(group: StripGroup): boolean {
    const join = joinShown.value;
    return (
        join !== null &&
        group.number !== null &&
        (group.number === join.number || group.number === join.number - 1)
    );
}

/** Scissors show on hover and focus, and while their cut is previewed from the toolbar. */
function cutVisibility(pageId: number): string {
    return shown.value?.kind === "cut" && shown.value.pageId === pageId
        ? "opacity-100"
        : "opacity-0 group-hover/cut:opacity-100 group-focus-visible/cut:opacity-100";
}

const { cutHint, joinHint } = useStripHints(() => props.groups);

// ---- Selecting ----

function onClick(event: MouseEvent, pageId: number): void {
    if (!props.editable) {
        return;
    }
    // Safari doesn't focus a button on a click; the arrow keys start from the focused page.
    if (event.currentTarget instanceof HTMLElement) {
        event.currentTarget.focus({ preventScroll: true });
    }
    emit("select", pageId, { toggle: event.metaKey || event.ctrlKey, range: event.shiftKey });
}

// ---- Dragging pages ----

/** Our own data type, so the drop isn't taken for files (see useFileDropGuard). */
const DRAG_TYPE = "application/x-trace-pages";
/** How far the two pages beside the drop place move apart, in px: a gap opens there. Not more
 * than the box's padding (8 px), so they stay inside their box. */
const GAP_SHIFT = 8;
const dragging = ref<number[]>([]);
const dropAt = ref<{ id: number; side: Side } | null>(null);

function onDragStart(event: DragEvent, pageId: number): void {
    if (!props.editable || !event.dataTransfer) {
        event.preventDefault();
        return;
    }
    // A page outside the selection is dragged alone (and becomes the selection).
    const ids: number[] = selectedIds.value.has(pageId) ? [...(props.selected ?? [])] : [pageId];
    if (!selectedIds.value.has(pageId)) {
        emit("select", pageId, { toggle: false, range: false });
    }
    dragging.value = ids;
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData(DRAG_TYPE, ids.join(","));
}

/** Over a page (or the scissors before one): the drop place, if a drop there changes anything. */
function onDragOverPage(event: DragEvent, pageId: number, side?: Side): void {
    if (dragging.value.length === 0 || !(event.currentTarget instanceof HTMLElement)) {
        return; // not our drag (e.g. files: the upload takes those)
    }
    const box: DOMRect = event.currentTarget.getBoundingClientRect();
    const at: Side = side ?? (event.clientX < box.left + box.width / 2 ? "before" : "after");
    if (dropAt.value?.id === pageId && dropAt.value.side === at) {
        return;
    }
    const useful: boolean =
        !dragging.value.includes(pageId) && (props.canDrop?.(dragging.value, pageId, at) ?? true);
    dropAt.value = useful ? { id: pageId, side: at } : null;
}

/** Anywhere in the strip (gaps, box borders): the drop goes where the marker is. */
function onDragOverStrip(event: DragEvent): void {
    if (dragging.value.length === 0) {
        return;
    }
    event.preventDefault();
    if (event.dataTransfer) {
        event.dataTransfer.dropEffect = dropAt.value ? "move" : "none";
    }
}

/** Out of the strip: no drop place. Moving between its pages also fires this, often without
 * telling where to (`relatedTarget` null), so the pointer's position decides then. */
function onDragLeaveStrip(event: DragEvent): void {
    const strip: EventTarget | null = event.currentTarget;
    if (!(strip instanceof HTMLElement)) {
        return;
    }
    const into: EventTarget | null = event.relatedTarget;
    const box: DOMRect = strip.getBoundingClientRect();
    const outside: boolean =
        into instanceof Node
            ? !strip.contains(into)
            : event.clientX <= box.left ||
              event.clientX >= box.right ||
              event.clientY <= box.top ||
              event.clientY >= box.bottom;
    if (outside) {
        dropAt.value = null;
    }
}

function onDrop(event: DragEvent): void {
    const target = dropAt.value;
    if (dragging.value.length === 0) {
        return;
    }
    event.preventDefault();
    if (target !== null) {
        emit("move", dragging.value, target.id, target.side);
    }
    endDrag();
}

function endDrag(): void {
    dragging.value = [];
    dropAt.value = null;
}

/** The two pages beside the drop place: the one before it moves left, the one after right.
 * At the start or end of a box only one is there, and nothing moves. */
const besideDrop = computed<{ before?: number; after?: number; key?: string }>(() => {
    const at = dropAt.value;
    if (at === null) {
        return {};
    }
    for (const group of props.groups) {
        const index: number = group.pages.findIndex((item) => item.page.id === at.id);
        if (index !== -1) {
            const neighbour: number | undefined =
                group.pages[at.side === "before" ? index - 1 : index + 1]?.page.id;
            return at.side === "before"
                ? { before: neighbour, after: at.id, key: group.key }
                : { before: at.id, after: neighbour, key: group.key };
        }
    }
    return {};
});

/** Whether a gap opens: a page on both sides of the drop place. */
const gapOpens = computed<boolean>(
    () => besideDrop.value.before !== undefined && besideDrop.value.after !== undefined,
);

function shiftOf(group: StripGroup, item: StripPage): string | undefined {
    if (gapOpens.value && besideDrop.value.before === item.page.id) {
        return `translateX(-${String(GAP_SHIFT)}px)`;
    }
    if (gapOpens.value && besideDrop.value.after === item.page.id) {
        return `translateX(${String(GAP_SHIFT)}px)`;
    }
    return inNewCopy(group, item) ? "translateX(6px)" : undefined;
}

/** Where the bar (6 px) goes, beside the page it's drawn on: in the middle of the opened gap
 * (half the 6 px gap, the page's shift, half the bar), or in the box's padding at its edge. */
const barOffset = computed<string>(() =>
    gapOpens.value ? `-${String(3 + GAP_SHIFT + 3)}px` : "-7px",
);
</script>

<template>
    <div
        class="flex flex-wrap items-start gap-x-4 gap-y-4"
        @dragover="onDragOverStrip"
        @dragleave="onDragLeaveStrip"
        @drop="onDrop"
        @dragend="endDrag"
    >
        <section
            v-for="(group, groupIndex) in groups"
            :id="group.copy ? `scan-copy-${String(group.copy.id)}` : undefined"
            :key="group.key"
            class="group/copy relative flex scroll-mt-24 flex-col gap-1.5 rounded-xl border p-2 transition-shadow"
            :class="[
                mismatch(group)
                    ? 'border-warning/50 bg-warning/5'
                    : group.copy
                      ? 'border-default bg-elevated/40'
                      : 'border-dashed border-default',
                {
                    'ring-2 ring-primary/60 ring-offset-2 ring-offset-default':
                        inJoin(group) || besideDrop.key === group.key,
                },
            ]"
            :aria-label="
                group.number !== null
                    ? t('scans.strip.copy', { n: group.number })
                    : t('scans.strip.setAside')
            "
            data-copy
        >
            <UButton
                v-if="canJoin(groupIndex)"
                icon="i-lucide-link-2"
                color="neutral"
                variant="outline"
                size="xs"
                square
                class="absolute top-1/2 -left-[1.375rem] z-10 -translate-y-1/2 rounded-full bg-default shadow-sm transition-opacity group-hover/copy:opacity-100 hover:text-primary focus-visible:opacity-100"
                :class="
                    shown?.kind === 'join' && shown.pageId === firstCounted(group)
                        ? 'text-primary opacity-100'
                        : 'opacity-0'
                "
                :title="joinHint(firstCounted(group))"
                :aria-label="t('scans.edit.joinPrevious')"
                data-join
                @click="emit('join', firstCounted(group))"
                @mouseenter="hovered = { kind: 'join', pageId: firstCounted(group) }"
                @mouseleave="hovered = null"
            />
            <header class="flex min-h-5 items-center gap-1.5 px-0.5 text-xs">
                <span
                    v-if="group.number !== null"
                    class="font-semibold text-highlighted tabular-nums"
                    >{{ t("scans.strip.copy", { n: group.number }) }}</span
                >
                <span v-else class="text-muted">{{ t("scans.strip.setAside") }}</span>
                <UBadge
                    v-if="variantOf(group) !== null"
                    :label="variantOf(group) ?? ''"
                    color="neutral"
                    variant="soft"
                    size="sm"
                />
                <UBadge
                    v-else-if="variants.size > 0 && group.copy"
                    :label="t('scans.strip.variantOpen')"
                    color="neutral"
                    variant="outline"
                    size="sm"
                />
                <UBadge
                    v-if="showGraded && group.copy?.graded"
                    :label="t('scans.strip.graded')"
                    :title="t('scans.strip.gradedHint')"
                    icon="i-lucide-clipboard-check"
                    color="primary"
                    variant="soft"
                    size="sm"
                    data-graded
                />
                <span
                    v-if="mismatch(group)"
                    class="ms-auto flex items-center gap-1 font-medium text-warning tabular-nums"
                    :title="t('scans.warnings.copyPageCount', { expected: pagesPerCopy ?? 0 })"
                    data-mismatch
                >
                    <UIcon name="i-lucide-triangle-alert" class="size-3.5" />
                    {{ t("scans.strip.otherPageCount", { n: group.counted }, group.counted) }}
                </span>
            </header>
            <div class="flex flex-wrap">
                <template v-for="(item, index) in group.pages" :key="item.page.id">
                    <div v-if="index > 0" class="relative w-1.5 shrink-0 self-stretch">
                        <button
                            v-if="canCut(group, index)"
                            type="button"
                            class="group/cut absolute inset-y-0 -inset-x-2 z-10 flex cursor-pointer items-center justify-center focus-visible:outline-none"
                            :title="cutHint(item.page.id)"
                            :aria-label="cutHint(item.page.id)"
                            data-cut
                            @click="emit('cut', item.page.id)"
                            @mouseenter="hovered = { kind: 'cut', pageId: item.page.id }"
                            @mouseleave="hovered = null"
                            @dragover="onDragOverPage($event, item.page.id, 'before')"
                        >
                            <span
                                class="h-full border-l-2 border-dashed border-primary transition-opacity"
                                :class="cutVisibility(item.page.id)"
                            />
                            <span
                                class="absolute grid size-6 place-items-center rounded-full bg-default text-primary shadow-sm ring-1 ring-primary/40 transition-opacity"
                                :class="cutVisibility(item.page.id)"
                            >
                                <UIcon name="i-lucide-scissors" class="size-3.5 rotate-90" />
                            </span>
                        </button>
                    </div>
                    <div
                        class="relative transition-transform duration-200 ease-out"
                        :style="{ transform: shiftOf(group, item) }"
                    >
                        <button
                            :id="`scan-page-${String(item.page.id)}`"
                            type="button"
                            class="relative block scroll-mt-24 overflow-hidden rounded-md transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
                            :class="[
                                selectedIds.has(item.page.id)
                                    ? 'ring-3 ring-primary'
                                    : 'ring-1 ring-default hover:ring-2 hover:ring-primary/50',
                                {
                                    'opacity-40': dragging.includes(item.page.id),
                                    'outline-2 outline-offset-2 outline-primary/70 outline-dashed':
                                        inNewCopy(group, item),
                                },
                            ]"
                            :style="{ width }"
                            :title="tooltip(item)"
                            :draggable="editable"
                            :aria-pressed="editable ? selectedIds.has(item.page.id) : undefined"
                            :data-page="item.page.id"
                            @click="onClick($event, item.page.id)"
                            @dblclick="emit('open', item.page.id)"
                            @keydown.enter.prevent="emit('open', item.page.id)"
                            @dragstart="onDragStart($event, item.page.id)"
                            @dragover="onDragOverPage($event, item.page.id)"
                        >
                            <ScanPageImage
                                :page="item.page"
                                :full="size === 'l'"
                                :alt="alt(group, item)"
                                :class="{ 'opacity-35 grayscale': item.page.set_aside }"
                            />
                            <span
                                v-if="item.place !== null"
                                class="absolute bottom-1 left-1 rounded bg-default/90 px-1 text-[11px] leading-4 font-medium text-toned tabular-nums shadow-xs"
                                >{{ item.place }}</span
                            >
                            <span
                                v-else
                                class="absolute inset-x-1 bottom-1 flex items-center justify-center gap-1 rounded bg-default/90 px-1 text-[11px] leading-4 text-muted"
                                data-set-aside
                            >
                                <UIcon name="i-lucide-eye-off" class="size-3 shrink-0" />
                                <span v-if="size !== 's'" class="truncate">{{
                                    item.page.empty
                                        ? t("scans.strip.empty")
                                        : t("scans.strip.aside")
                                }}</span>
                            </span>
                            <span
                                v-if="item.page.auto_rotated"
                                class="absolute top-1 right-1 grid size-5 place-items-center rounded-full bg-info text-inverted shadow-xs"
                                data-turned
                            >
                                <UIcon name="i-lucide-rotate-cw" class="size-3" />
                            </span>
                            <span
                                v-if="selectedIds.has(item.page.id)"
                                class="absolute top-1 left-1 grid size-5 place-items-center rounded-full bg-primary text-inverted shadow-xs"
                                data-selected
                            >
                                <UIcon name="i-lucide-check" class="size-3.5" />
                            </span>
                        </button>
                        <span
                            v-if="dropAt?.id === item.page.id"
                            class="pointer-events-none absolute -inset-y-1 z-10 w-1.5 rounded-full bg-primary shadow-[0_0_0_3px] shadow-primary/25 before:absolute before:-top-1.5 before:left-1/2 before:size-3 before:-translate-x-1/2 before:rounded-full before:bg-primary after:absolute after:-bottom-1.5 after:left-1/2 after:size-3 after:-translate-x-1/2 after:rounded-full after:bg-primary"
                            :style="
                                dropAt.side === 'before'
                                    ? { left: barOffset }
                                    : { right: barOffset }
                            "
                            data-drop-marker
                        />
                    </div>
                </template>
            </div>
        </section>
    </div>
</template>
