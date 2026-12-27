<script setup lang="ts">
/**
 * The page strip with everything to change it by hand (M3 step 5): select pages like files in
 * Finder, then turn them, set them aside or bring them back, cut or join copies, drag pages
 * elsewhere; from the toolbar, the right-click menu or the keyboard. Every change is saved at
 * once and can be undone (toast, Cmd/Ctrl+Z). After a change in a stack split by the page
 * count, it offers to split the rest of that stack again.
 */
import type { ContextMenuItem } from "@nuxt/ui";
import { useEventListener } from "@vueuse/core";
import { computed, nextTick, ref } from "vue";
import { useI18n } from "vue-i18n";

import type { Scans } from "@/api/scans";
import InfoTip from "@/components/InfoTip.vue";
import type { ViewerActions } from "@/components/ScanPageViewer.vue";
import ScanStrip, { type StripSize } from "@/components/ScanStrip.vue";
import type { Resource } from "@/composables/useResource";
import { useSelection } from "@/composables/useSelection";
import { useStripEdits } from "@/composables/useStripEdits";
import { useStripHints } from "@/composables/useStripHints";
import type { StripGroup, StripPreview } from "@/scans";
import {
    bringBack,
    cutBefore,
    joinWithPrevious,
    move,
    setAside,
    stripFrom,
    turn,
    type EditStrip,
    type Side,
} from "@/stripEdits";

const props = defineProps<{
    examId: number;
    scans: Resource<Scans>;
    /** What the strip shows (without the uploads being deleted, maybe without set-aside pages). */
    groups: StripGroup[];
    pagesPerCopy: number | null;
    /** Copies without the printed number of pages (marked in the strip). */
    oddCopies: ReadonlySet<number>;
    variants: Map<number, string>;
    uploadNames: Map<number, string>;
    size: StripSize;
    editable: boolean;
}>();
/** Open a page large; with `actions` while the strip can be changed. */
const emit = defineEmits<{ open: [pageId: number, actions?: ViewerActions] }>();
const { t } = useI18n();

const edits = useStripEdits(() => props.examId, props.scans.data, props.scans.reload);

/** The pages shown, in strip order: what can be selected. */
const shownIds = computed<number[]>(() =>
    props.groups.flatMap((group) => group.pages.map((item) => item.page.id)),
);
const selection = useSelection(() => shownIds.value);
const count = computed<number>(() => selection.selected.value.length);

/** Where each shown page is: its copy's number, and whether it counts. */
const places = computed<Map<number, { number: number | null; counts: boolean }>>(() => {
    const map = new Map<number, { number: number | null; counts: boolean }>();
    for (const group of props.groups) {
        for (const item of group.pages) {
            map.set(item.page.id, { number: group.number, counts: item.place !== null });
        }
    }
    return map;
});
/** Whether every selected page is set aside: then "Bring back" instead of "Set aside". */
const allAside = computed<boolean>(
    () => count.value > 0 && selection.selected.value.every((id) => !places.value.get(id)?.counts),
);
/** The one selected page, for "New copy from here" and "Join with the copy before". */
const single = computed<number | null>(() =>
    count.value === 1 ? (selection.selected.value[0] ?? null) : null,
);

/** The strip as stored right now: all its pages, also those not shown. */
const stored = computed<EditStrip>(() =>
    props.scans.data.value ? stripFrom(props.scans.data.value) : [],
);

/** Whether a change would do something. */
function possible(compute: (strip: EditStrip) => unknown): boolean {
    return compute(stored.value) !== null;
}

// ---- The changes ----

function turnSelected(degrees: number): void {
    const ids = new Set(selection.selected.value);
    edits.change(t("scans.edit.turned", { n: ids.size }, ids.size), (s) => turn(s, ids, degrees));
}

function toggleAside(): void {
    const ids = new Set(selection.selected.value);
    if (allAside.value) {
        edits.change(t("scans.edit.broughtBack", { n: ids.size }, ids.size), (s) =>
            bringBack(s, ids),
        );
    } else {
        edits.change(t("scans.edit.setAside", { n: ids.size }, ids.size), (s) => setAside(s, ids));
    }
}

function cut(pageId: number): void {
    edits.change(t("scans.edit.cut"), (s) => cutBefore(s, pageId));
}

function join(pageId: number): void {
    edits.change(t("scans.edit.joined"), (s) => joinWithPrevious(s, pageId));
}

/** Whether dropping these pages there would change the strip (else no drop marker). */
function canDrop(ids: number[], targetId: number, side: Side): boolean {
    return possible((s) => move(s, new Set(ids), targetId, side));
}

function movePages(ids: number[], targetId: number, side: Side): void {
    const moving = new Set(ids);
    edits.change(t("scans.edit.moved", { n: ids.length }, ids.length), (s) =>
        move(s, moving, targetId, side),
    );
}

// ---- Toolbar and menu ----

interface Action {
    label: string;
    icon: string;
    kbds?: string[];
    /** What it would do, in words (tooltip). */
    hint?: string;
    /** What the strip shows while the mouse is on the button. */
    preview?: StripPreview;
    run: () => void;
}

const turnActions = computed<Action[]>(() => [
    {
        label: t("scans.edit.turnLeft"),
        icon: "i-lucide-rotate-ccw",
        kbds: ["shift", "r"],
        run: () => {
            turnSelected(-90);
        },
    },
    {
        label: t("scans.edit.turnRight"),
        icon: "i-lucide-rotate-cw",
        kbds: ["r"],
        run: () => {
            turnSelected(90);
        },
    },
    {
        label: t("scans.edit.turnAround"),
        icon: "i-lucide-refresh-cw",
        run: () => {
            turnSelected(180);
        },
    },
]);

const asideAction = computed<Action>(() =>
    allAside.value
        ? {
              label: t("scans.edit.bringBack"),
              icon: "i-lucide-eye",
              kbds: ["backspace"],
              run: toggleAside,
          }
        : {
              label: t("scans.edit.setAsideAction"),
              icon: "i-lucide-eye-off",
              kbds: ["backspace"],
              run: toggleAside,
          },
);

const { cutHint, joinHint } = useStripHints(() => props.groups);

/** "New copy from this page" and "Join with the copy before", where they'd change something. */
const copyActions = computed<Action[]>(() => {
    const id: number | null = single.value;
    if (id === null) {
        return [];
    }
    const actions: Action[] = [];
    if (possible((s) => cutBefore(s, id))) {
        actions.push({
            label: t("scans.edit.cutHere"),
            icon: "i-lucide-scissors",
            hint: cutHint(id),
            preview: { kind: "cut", pageId: id },
            run: () => {
                cut(id);
            },
        });
    }
    if (possible((s) => joinWithPrevious(s, id))) {
        actions.push({
            label: t("scans.edit.joinPrevious"),
            icon: "i-lucide-link-2",
            hint: joinHint(id),
            preview: { kind: "join", pageId: id },
            run: () => {
                join(id);
            },
        });
    }
    return actions;
});

function menuItem(action: Action): ContextMenuItem {
    return { label: action.label, icon: action.icon, kbds: action.kbds, onSelect: action.run };
}

const menu = computed<ContextMenuItem[][]>(() => {
    if (!props.editable) {
        return [];
    }
    if (count.value === 0) {
        return [
            [
                {
                    label: t("scans.edit.selectAll"),
                    icon: "i-lucide-square-check-big",
                    kbds: ["meta", "a"],
                    onSelect: selection.selectAll,
                },
            ],
        ];
    }
    const open: ContextMenuItem[] =
        single.value === null
            ? []
            : [
                  {
                      label: t("scans.edit.open"),
                      icon: "i-lucide-maximize-2",
                      kbds: ["enter"],
                      onSelect: () => {
                          openLarge(single.value ?? 0);
                      },
                  },
              ];
    return [
        open,
        turnActions.value.map(menuItem),
        copyActions.value.map(menuItem),
        [menuItem(asideAction.value)],
    ].filter((group) => group.length > 0);
});

/** A right-click on a page selects it (unless it's selected already); on empty space it
 * clears the selection, and the menu offers "Select all". */
function onContextmenu(event: MouseEvent): void {
    const page: Element | null =
        event.target instanceof Element ? event.target.closest("[data-page]") : null;
    const id = Number(page?.getAttribute("data-page"));
    if (page && Number.isInteger(id)) {
        selection.ensure(id);
    } else {
        selection.clear();
    }
    if (!props.editable) {
        event.stopPropagation(); // the browser's own menu
    }
}

// ---- The large view ----

/** The large view's buttons and keys change one page, like the toolbar. */
const viewerActions: ViewerActions = {
    turn: (pageId, degrees) => {
        edits.change(t("scans.edit.turned", { n: 1 }, 1), (s) =>
            turn(s, new Set([pageId]), degrees),
        );
    },
    toggleAside: (pageId) => {
        const aside: boolean = stored.value.find((item) => item.id === pageId)?.copy === null;
        const ids = new Set([pageId]);
        if (aside) {
            edits.change(t("scans.edit.broughtBack", { n: 1 }, 1), (s) => bringBack(s, ids));
        } else {
            edits.change(t("scans.edit.setAside", { n: 1 }, 1), (s) => setAside(s, ids));
        }
    },
    undo: edits.undo,
};

function openLarge(pageId: number): void {
    emit("open", pageId, props.editable ? viewerActions : undefined);
}

// ---- Keyboard ----

/** The element the strip is in: keys typed while the focus is elsewhere on the Scans step
 * (a toolbar button, nothing at all) work too. */
const stripArea = ref<HTMLElement | null>(null);

function focusPage(id: number | undefined): void {
    if (id !== undefined) {
        void nextTick(() => document.getElementById(`scan-page-${String(id)}`)?.focus());
    }
}

/** Not for the strip: typing in a field, a dialog or a menu is open, or nothing is editable. */
function notOurs(event: KeyboardEvent): boolean {
    const target: EventTarget | null = event.target;
    const typing: boolean =
        target instanceof HTMLElement &&
        (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));
    return (
        !props.editable ||
        event.altKey ||
        typing ||
        document.querySelector("[role='dialog'], [role='menu']") !== null
    );
}

/** The strip's keys, anywhere on the Scans step. */
useEventListener(window, "keydown", (event: KeyboardEvent) => {
    if (event.defaultPrevented || notOurs(event)) {
        return; // e.g. Enter on a page: the page opens itself
    }
    const withCmd: boolean = event.metaKey || event.ctrlKey;
    const key: string = event.key.toLowerCase();
    const onButton: boolean =
        event.target instanceof HTMLElement &&
        event.target.closest("button, a") !== null &&
        !stripArea.value?.contains(event.target);
    if (withCmd && key === "z" && !event.shiftKey) {
        edits.undo();
    } else if (withCmd && key === "a") {
        selection.selectAll();
    } else if (withCmd || count.value === 0) {
        return; // the rest needs selected pages
    } else if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
        focusPage(selection.move(event.key === "ArrowRight" ? 1 : -1, event.shiftKey));
    } else if (event.key === "Escape") {
        selection.clear();
    } else if (event.key === "Backspace" || event.key === "Delete") {
        toggleAside();
    } else if (key === "r") {
        turnSelected(event.shiftKey ? -90 : 90);
    } else if (event.key === "Enter" && single.value !== null && !onButton) {
        openLarge(single.value);
    } else {
        return;
    }
    event.preventDefault();
});

/** What the strip previews: the toolbar's cut or join while the mouse is on it. Only while
 * that button is still there: it goes with the selection, without the mouse leaving it. */
const hoveredAction = ref<StripPreview | null>(null);
const preview = computed<StripPreview | null>(() => {
    const hovered: StripPreview | null = hoveredAction.value;
    const there: boolean = copyActions.value.some(
        (action) =>
            action.preview?.kind === hovered?.kind && action.preview?.pageId === hovered?.pageId,
    );
    return there ? hovered : null;
});

const offerNumber = computed<number | null>(() =>
    edits.offer.value === null ? null : (places.value.get(edits.offer.value)?.number ?? null),
);
const offerUpload = computed<string>(() => {
    const id: number | undefined = props.scans.data.value?.pages.find(
        (page) => page.id === edits.offer.value,
    )?.upload_id;
    return id === undefined ? "" : (props.uploadNames.get(id) ?? "");
});
</script>

<template>
    <div class="flex flex-col gap-3">
        <!-- The toolbar and the offer stay in view while the strip scrolls. -->
        <div v-if="editable" class="sticky top-0 z-20 flex flex-col gap-2">
            <div
                class="flex min-h-12 flex-wrap items-center gap-2 rounded-xl border border-default bg-default/90 px-3 py-2 shadow-xs backdrop-blur"
                data-strip-toolbar
            >
                <template v-if="count > 0">
                    <span class="me-1 text-sm font-medium text-highlighted tabular-nums">{{
                        t("scans.edit.selected", { n: count }, count)
                    }}</span>
                    <UTooltip
                        v-for="action in turnActions"
                        :key="action.label"
                        :text="action.label"
                        :kbds="action.kbds"
                    >
                        <UButton
                            :icon="action.icon"
                            color="neutral"
                            variant="ghost"
                            square
                            :aria-label="action.label"
                            @click="action.run"
                        />
                    </UTooltip>
                    <USeparator orientation="vertical" class="h-5" />
                    <UTooltip v-for="action in copyActions" :key="action.label" :text="action.hint">
                        <UButton
                            :icon="action.icon"
                            :label="action.label"
                            color="neutral"
                            variant="ghost"
                            :data-strip-action="action.preview?.kind"
                            @click="
                                hoveredAction = null;
                                action.run();
                            "
                            @mouseenter="hoveredAction = action.preview ?? null"
                            @mouseleave="hoveredAction = null"
                            @focus="hoveredAction = action.preview ?? null"
                            @blur="hoveredAction = null"
                        />
                    </UTooltip>
                    <UTooltip :text="asideAction.label" :kbds="asideAction.kbds">
                        <UButton
                            :icon="asideAction.icon"
                            :label="asideAction.label"
                            color="neutral"
                            variant="ghost"
                            @click="asideAction.run"
                        />
                    </UTooltip>
                    <UButton
                        icon="i-lucide-x"
                        color="neutral"
                        variant="ghost"
                        square
                        :aria-label="t('scans.edit.clear')"
                        :title="t('scans.edit.clear')"
                        @click="selection.clear()"
                    />
                </template>
                <template v-else>
                    <UButton
                        :label="t('scans.edit.selectAll')"
                        icon="i-lucide-square-check-big"
                        color="neutral"
                        variant="ghost"
                        size="sm"
                        @click="selection.selectAll()"
                    />
                    <InfoTip :text="t('scans.edit.hint')" />
                </template>
                <UTooltip :text="t('common.undo')" :kbds="['meta', 'z']">
                    <UButton
                        class="ms-auto"
                        icon="i-lucide-undo-2"
                        :label="t('common.undo')"
                        color="neutral"
                        variant="outline"
                        size="sm"
                        :disabled="!edits.canUndo.value"
                        data-strip-undo
                        @click="edits.undo()"
                    />
                </UTooltip>
            </div>

            <UAlert
                v-if="edits.offer.value !== null && offerNumber !== null"
                class="bg-default shadow-sm"
                color="info"
                variant="outline"
                icon="i-lucide-split"
                :title="t('scans.edit.offerTitle', { n: offerNumber, name: offerUpload })"
                :description="t('scans.edit.offerText', { per: pagesPerCopy ?? 0 })"
                :actions="[
                    {
                        label: t('scans.edit.splitAgainButton', { per: pagesPerCopy ?? 0 }),
                        color: 'info',
                        icon: 'i-lucide-split',
                        onClick: edits.splitAgain,
                    },
                    {
                        label: t('scans.edit.offerDismiss'),
                        color: 'neutral',
                        variant: 'ghost',
                        onClick: edits.dismissOffer,
                    },
                ]"
                data-split-offer
            />
        </div>

        <UContextMenu :items="menu" :disabled="!editable">
            <div ref="stripArea" @contextmenu="onContextmenu">
                <ScanStrip
                    :groups="groups"
                    :pages-per-copy="pagesPerCopy"
                    :odd-copies="oddCopies"
                    :variants="variants"
                    :upload-names="uploadNames"
                    :size="size"
                    :editable="editable"
                    :selected="selection.selected.value"
                    :preview="preview"
                    :can-drop="canDrop"
                    @open="openLarge"
                    @select="selection.click"
                    @cut="cut"
                    @join="join"
                    @move="movePages"
                />
            </div>
        </UContextMenu>
    </div>
</template>
