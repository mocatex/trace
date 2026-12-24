<script setup lang="ts">
/**
 * The region editor: where each answer is on a copy's pages, and what the AI must not see
 * (masks), drawn once per form (variant) on a scanned copy. Any copy can be shown, to check
 * that the regions fit; one page at a time.
 *
 * Drawing: drag on the page; a small menu suggests the next exercise without a region, Enter
 * takes it. With an exercise or Mask picked in the list, every drag draws one for it right
 * away, also over other regions. Regions are moved and resized with the mouse, changed with
 * Enter or a right-click, deleted with Backspace. Every change is saved at once; Cmd/Ctrl+Z
 * undoes it (and the toast's Undo, except after a move or resize).
 */
import type { ContextMenuItem, SelectItem, TabsItem } from "@nuxt/ui";
import { useEventListener } from "@vueuse/core";
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import type { Exam, ExamForm, ExerciseSummary } from "@/api/exams";
import { fetchRegions, type Regions } from "@/api/regions";
import { fetchScans, type ScanPage, type Scans } from "@/api/scans";
import AnswerPreview from "@/components/AnswerPreview.vue";
import EmptyState from "@/components/EmptyState.vue";
import RegionAssignMenu, { type AssignOption } from "@/components/RegionAssignMenu.vue";
import RegionCanvas, { type CanvasRegion } from "@/components/RegionCanvas.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import { useRegionEdits } from "@/composables/useRegionEdits";
import { useResource } from "@/composables/useResource";
import { courseArchived } from "@/examState";
import { errorMessage } from "@/i18n";
import {
    copiesOfForm,
    exerciseColor,
    fieldsOf,
    firstCopy,
    marginOf,
    MASK_COLOR,
    onePagePerExercise,
    onePageStart,
    pageFit,
    sameTarget,
    suggestedTarget,
    targetOf,
    type CopyChoice,
    type EditRegion,
    type Rect,
    type Target,
} from "@/regions";
import { paths } from "@/router/paths";
import { A4, shownRatio } from "@/scans";

/** As tall as the window allows, so a large answer box can be drawn without scrolling; never
 * less than 30rem. */
const PAGE_HEIGHT = "max(30rem, 100dvh - 12rem)";

const props = defineProps<{ exam: Exam }>();
const { t } = useI18n();

const scans = useResource<Scans>(() => fetchScans(props.exam.id));
const regions = useResource<Regions>(() => fetchRegions(props.exam.id));
/** Regions may have changed: the step bar shows whether every exercise has one. */
const emit = defineEmits<{ changed: [] }>();
watch(regions.data, () => {
    emit("changed");
});
const edits = useRegionEdits(regions.data, regions.reload);

/** Regions change while the scans come in, unless the class or module is archived. */
const changeable = computed<boolean>(
    () => props.exam.status === "ingest" && !courseArchived(props.exam.course),
);

// ---- The form (variant), the copy and the page shown ----

const chosenFormId = ref<number>();
const form = computed<ExamForm | undefined>(
    () => props.exam.forms.find((f) => f.id === chosenFormId.value) ?? props.exam.forms[0],
);
const exercises = computed<ExerciseSummary[]>(() => form.value?.exercises ?? []);

const pagesPerCopy = computed<number | null>(() => scans.data.value?.pages_per_copy ?? null);
const choices = computed<CopyChoice[]>(() =>
    form.value ? copiesOfForm(scans.data.value?.copies ?? [], form.value.id) : [],
);
const chosenCopyId = ref<number>();
const choice = computed<CopyChoice | undefined>(
    () =>
        choices.value.find((c) => c.copy.id === chosenCopyId.value) ??
        firstCopy(choices.value, pagesPerCopy.value),
);
const copyId = computed<number | undefined>({
    get: () => choice.value?.copy.id,
    set: (id) => {
        chosenCopyId.value = id;
    },
});

const pageNumber = ref<number>(1);
const pagesById = computed<Map<number, ScanPage>>(
    () => new Map((scans.data.value?.pages ?? []).map((page) => [page.id, page])),
);
/** The shown copy's page at that place; undefined when the copy is shorter. */
const page = computed<ScanPage | undefined>(() => {
    const id: number | undefined = choice.value?.copy.page_ids[pageNumber.value - 1];
    return id === undefined ? undefined : pagesById.value.get(id);
});

function goPage(by: -1 | 1): void {
    const next: number = pageNumber.value + by;
    if (next >= 1 && next <= (pagesPerCopy.value ?? 1)) {
        pageNumber.value = next;
    }
}

const formTabs = computed<TabsItem[]>(() =>
    props.exam.forms.map((f) => ({
        label: t("exams.variant", { label: f.label ?? "" }),
        value: String(f.id),
    })),
);
const formTab = computed<string | undefined>({
    get: () => (form.value ? String(form.value.id) : undefined),
    set: (value) => {
        chosenFormId.value = Number(value);
    },
});

const copyItems = computed<SelectItem[]>(() =>
    choices.value.map((c) => ({
        label: c.known
            ? t("regions.copy", { n: c.number })
            : t("regions.copyUnknownVariant", { n: c.number }),
        value: c.copy.id,
        description:
            c.copy.page_ids.length === pagesPerCopy.value
                ? undefined
                : t("regions.copyPages", { n: c.copy.page_ids.length }, c.copy.page_ids.length),
    })),
);

// ---- The form's regions, as shown ----

interface Shown {
    region: EditRegion;
    key: string;
    label: string;
    description: string;
    color: string;
}

const formRegions = computed<EditRegion[]>(() => (form.value ? edits.shown(form.value.id) : []));

/** "What the AI sees" for the shown copy. */
const aiViewOpen = ref<boolean>(false);

const colors = computed<Map<number, string>>(
    () => new Map(exercises.value.map((e, index) => [e.id, exerciseColor(index)])),
);
const labels = computed<Map<number, string>>(
    () => new Map(exercises.value.map((e) => [e.id, e.label])),
);

/** Each region with its look; an answer in several regions gets its part number, in the
 * order the AI reads them (page by page, top to bottom). */
const shownRegions = computed<Shown[]>(() => {
    const parts = new Map<number, EditRegion[]>();
    for (const region of formRegions.value) {
        if (region.exercise_id !== null) {
            parts.set(region.exercise_id, [...(parts.get(region.exercise_id) ?? []), region]);
        }
    }
    for (const list of parts.values()) {
        list.sort((a, b) => a.page - b.page || a.y - b.y || a.x - b.x);
    }
    return formRegions.value.map((region, index) => {
        const key: string = region.id === null ? `new-${String(index)}` : `r${String(region.id)}`;
        if (region.exercise_id === null) {
            return {
                region,
                key,
                label: t("regions.mask"),
                description: t("regions.mask"),
                color: MASK_COLOR,
            };
        }
        const label: string = labels.value.get(region.exercise_id) ?? "?";
        const all: EditRegion[] = parts.get(region.exercise_id) ?? [];
        const part: number = all.indexOf(region) + 1;
        return {
            region,
            key,
            label: all.length > 1 ? `${label} · ${String(part)}/${String(all.length)}` : label,
            description:
                all.length > 1
                    ? t("regions.describePart", { label, part, total: all.length })
                    : t("regions.describe", { label }),
            color: colors.value.get(region.exercise_id) ?? MASK_COLOR,
        };
    });
});

const canvasRegions = computed<CanvasRegion[]>(() =>
    shownRegions.value
        .filter((s) => s.region.page === pageNumber.value)
        .map((s) => ({
            key: s.key,
            saved: s.region.id !== null,
            rect: s.region,
            color: s.color,
            label: s.label,
            description: s.description,
            mask: s.region.kind === "mask",
        })),
);

const onPage = computed<Map<number, number>>(() => {
    const counts = new Map<number, number>();
    for (const region of formRegions.value) {
        counts.set(region.page, (counts.get(region.page) ?? 0) + 1);
    }
    return counts;
});
const pageTabs = computed<TabsItem[]>(() =>
    Array.from({ length: pagesPerCopy.value ?? 0 }, (_, index) => {
        const n: number = onPage.value.get(index + 1) ?? 0;
        return {
            label: t("regions.page", { n: index + 1 }),
            value: String(index + 1),
            badge: n > 0 ? { label: String(n), color: "neutral", variant: "soft" } : undefined,
        };
    }),
);
const pageTab = computed<string>({
    get: () => String(pageNumber.value),
    set: (value) => {
        pageNumber.value = Number(value);
    },
});

const counts = computed<Map<number, number>>(() => {
    const found = new Map<number, number>();
    for (const region of formRegions.value) {
        if (region.exercise_id !== null) {
            found.set(region.exercise_id, (found.get(region.exercise_id) ?? 0) + 1);
        }
    }
    return found;
});
const masks = computed<number>(() => formRegions.value.filter((r) => r.kind === "mask").length);
const missing = computed<number>(
    () => exercises.value.filter((e) => !counts.value.has(e.id)).length,
);

const margin = computed<{ x: number; y: number }>(() =>
    page.value ? marginOf(page.value, regions.data.value?.margin_pixels ?? 0) : { x: 0, y: 0 },
);

// ---- Picking, drawing and choosing what a region is for ----

/** Picked in the list: every drag draws a region for it, without the menu (also over other
 * regions), until it's unpicked (click it again, or Esc). */
const picked = ref<Target | null>(null);
const selectedKey = ref<string | null>(null);
/** A region just drawn, waiting for the menu. */
const draft = ref<{ rect: Rect; page: number } | null>(null);
/** The menu is open: for the draft (key null) or a region already drawn. */
const assigning = ref<{ key: string | null } | null>(null);

const selected = computed<Shown | undefined>(() =>
    shownRegions.value.find((s) => s.key === selectedKey.value),
);

watch([() => form.value?.id, pageNumber, () => choice.value?.copy.id], () => {
    cancelDraft();
    selectedKey.value = null;
});
watch(
    () => form.value?.id,
    () => {
        picked.value = null;
        pageNumber.value = 1;
    },
);

function pick(target: Target): void {
    picked.value = picked.value && sameTarget(picked.value, target) ? null : target;
    cancelDraft();
    selectedKey.value = null; // the next drag draws, wherever it starts
}

function cancelDraft(): void {
    draft.value = null;
    assigning.value = null;
}

const options = computed<AssignOption[]>(() => [
    ...exercises.value.map((exercise, index) => ({
        target: { kind: "answer" as const, exerciseId: exercise.id },
        label: exercise.label,
        detail: exercise.title ?? exercise.task_start,
        color: exerciseColor(index),
        missing: !counts.value.has(exercise.id),
    })),
    {
        target: { kind: "mask" },
        label: t("regions.mask"),
        detail: t("regions.maskDetail"),
        color: MASK_COLOR,
        missing: false,
    },
]);

const suggested = computed<Target>(() => {
    if (assigning.value?.key && selected.value) {
        return targetOf(selected.value.region); // changing a region: its own target first
    }
    return suggestedTarget(picked.value, exercises.value, formRegions.value);
});

function whatFor(target: Target): string {
    return target.kind === "mask"
        ? t("regions.mask")
        : t("regions.describe", { label: labels.value.get(target.exerciseId) ?? "?" });
}

function onSelect(key: string | null): void {
    cancelDraft();
    selectedKey.value = key;
}

function onDraw(rect: Rect): void {
    selectedKey.value = null;
    if (picked.value !== null) {
        void addRegion(picked.value, { rect, page: pageNumber.value });
        return;
    }
    draft.value = { rect, page: pageNumber.value };
    assigning.value = { key: null };
}

/** Saves a drawn region for `target` and selects it. */
async function addRegion(target: Target, drawn: { rect: Rect; page: number }): Promise<void> {
    const formId: number | undefined = form.value?.id;
    if (formId === undefined) {
        return;
    }
    const added: number[] = await edits.change(
        target.kind === "mask"
            ? t("regions.maskDrawn")
            : t("regions.drawn", { what: whatFor(target) }),
        formId,
        (list) => [...list, { id: null, ...fieldsOf(target), page: drawn.page, ...drawn.rect }],
    );
    if (added[0] !== undefined) {
        selectedKey.value = `r${String(added[0])}`;
    }
}

/** Whatever's open in the menu gets the target. */
async function choose(target: Target): Promise<void> {
    const formId: number | undefined = form.value?.id;
    const open = assigning.value;
    if (formId === undefined || open === null) {
        return;
    }
    if (open.key === null) {
        const drawn = draft.value;
        cancelDraft();
        if (drawn !== null) {
            await addRegion(target, drawn);
        }
        return;
    }
    assigning.value = null;
    reassign(open.key, target);
}

function regionId(key: string): number | null {
    return shownRegions.value.find((s) => s.key === key)?.region.id ?? null;
}

function reassign(key: string, target: Target): void {
    const id: number | null = regionId(key);
    if (id === null || form.value === undefined) {
        return;
    }
    void edits.change(
        target.kind === "mask"
            ? t("regions.nowMask")
            : t("regions.nowFor", { what: whatFor(target) }),
        form.value.id,
        (list) => {
            const found: boolean = list.some((r) => r.id === id);
            return found
                ? list.map((r) => (r.id === id ? { ...r, ...fieldsOf(target) } : r))
                : null;
        },
    );
}

function onChange(key: string, rect: Rect): void {
    const id: number | null = regionId(key);
    if (id === null || form.value === undefined) {
        return;
    }
    void edits.change(
        t("regions.changed"),
        form.value.id,
        (list) =>
            list.some((r) => r.id === id)
                ? list.map((r) => (r.id === id ? { ...r, ...rect } : r))
                : null,
        { note: true }, // saved at once: no Undo button needed (Cmd+Z still undoes it)
    );
}

function deleteSelected(): void {
    const key: string | null = selectedKey.value;
    const id: number | null = key === null ? null : regionId(key);
    if (id === null || form.value === undefined) {
        return;
    }
    selectedKey.value = null;
    void edits.change(t("regions.deleted"), form.value.id, (list) =>
        list.some((r) => r.id === id) ? list.filter((r) => r.id !== id) : null,
    );
}

// ---- "One page per exercise" ----

const onePageFrom = computed<number | null>(() =>
    onePageStart(exercises.value.length, pagesPerCopy.value),
);

function onePage(): void {
    const formId: number | undefined = form.value?.id;
    if (formId === undefined || onePageFrom.value === null) {
        return;
    }
    cancelDraft();
    selectedKey.value = null;
    void edits.change(
        t("regions.onePageDone", { n: exercises.value.length }, exercises.value.length),
        formId,
        (list) => onePagePerExercise(exercises.value, pagesPerCopy.value, list),
    );
}

// ---- The menu's place: beside the region, inside the page ----

const menuRect = computed<Rect | null>(() => {
    if (assigning.value === null) {
        return null;
    }
    return assigning.value.key === null
        ? (draft.value?.rect ?? null)
        : (selected.value?.region ?? null);
});

const menuStyle = computed<Record<string, string>>(() => {
    const rect: Rect | null = menuRect.value;
    if (rect === null) {
        return {};
    }
    const style: Record<string, string> = {
        left: `clamp(0px, ${String(rect.x * 100)}%, calc(100% - 16rem))`,
    };
    const bottom: number = rect.y + rect.height;
    if (bottom <= 0.65) {
        style.top = `calc(${String(bottom * 100)}% + 0.5rem)`;
    } else if (rect.y >= 0.35) {
        style.bottom = `calc(${String((1 - rect.y) * 100)}% + 0.5rem)`;
    } else {
        style.top = `calc(${String(rect.y * 100)}% + 1.75rem)`; // a region over most of the page
    }
    return style;
});

// ---- Right-click and keys ----

const menu = computed<ContextMenuItem[][]>(() => {
    if (!changeable.value) {
        return [];
    }
    const region: Shown | undefined = selected.value;
    if (region === undefined) {
        return [
            [
                {
                    label: t("regions.onePage"),
                    icon: "i-lucide-file-stack",
                    disabled: onePageFrom.value === null,
                    onSelect: onePage,
                },
            ],
            [
                {
                    label: t("common.undo"),
                    icon: "i-lucide-undo-2",
                    kbds: ["meta", "z"],
                    disabled: !edits.canUndo.value,
                    onSelect: edits.undo,
                },
            ],
        ];
    }
    const current: Target = targetOf(region.region);
    return [
        options.value.map((option) => ({
            label:
                option.target.kind === "mask"
                    ? option.label
                    : t("regions.describe", { label: option.label }),
            type: "checkbox" as const,
            checked: sameTarget(option.target, current),
            onSelect: () => {
                reassign(region.key, option.target);
            },
        })),
        [
            {
                label: t("regions.delete"),
                icon: "i-lucide-trash-2",
                color: "error" as const,
                kbds: ["backspace"],
                onSelect: deleteSelected,
            },
        ],
    ];
});

/** A right-click on a region selects it; on the page it clears the selection. */
function onContextmenu(event: MouseEvent): void {
    const element: Element | null =
        event.target instanceof Element ? event.target.closest("[data-region]") : null;
    const key: string | null = element?.getAttribute("data-region") ?? null;
    const saved: boolean = key !== null && regionId(key) !== null;
    onSelect(saved ? key : null);
    if (!changeable.value) {
        event.stopPropagation(); // the browser's own menu
    }
}

/** Not for the editor: typing, a dialog, a menu or tabs have the keys. */
function notOurs(event: KeyboardEvent): boolean {
    const target: EventTarget | null = event.target;
    const element: HTMLElement | null = target instanceof HTMLElement ? target : null;
    const typing: boolean =
        element !== null &&
        (element.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(element.tagName));
    return (
        event.altKey ||
        typing ||
        assigning.value !== null ||
        element?.closest("[role='tablist']") != null ||
        document.querySelector("[role='dialog'], [role='menu']") !== null
    );
}

useEventListener(window, "keydown", (event: KeyboardEvent) => {
    if (event.defaultPrevented || notOurs(event)) {
        return;
    }
    const withCmd: boolean = event.metaKey || event.ctrlKey;
    const onButton: boolean =
        event.target instanceof HTMLElement && event.target.closest("button, a") !== null;
    if (withCmd && event.key.toLowerCase() === "z" && !event.shiftKey) {
        if (!changeable.value) {
            return;
        }
        edits.undo();
    } else if (withCmd || event.shiftKey) {
        return;
    } else if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
        goPage(event.key === "ArrowLeft" ? -1 : 1);
    } else if (event.key === "Escape" && selectedKey.value !== null) {
        selectedKey.value = null;
    } else if (event.key === "Escape" && picked.value !== null) {
        picked.value = null;
    } else if (
        (event.key === "Backspace" || event.key === "Delete") &&
        selected.value &&
        changeable.value
    ) {
        deleteSelected();
    } else if (event.key === "Enter" && selected.value && changeable.value && !onButton) {
        assigning.value = { key: selected.value.key };
    } else {
        return;
    }
    event.preventDefault();
});

const loadError = computed<unknown>(() => scans.error.value ?? regions.error.value);
/** The shape of the copy's first page, for a page the copy lacks. */
const ratio = computed<number>(() => {
    const first: number | undefined = choice.value?.copy.page_ids[0];
    const like: ScanPage | undefined = first === undefined ? undefined : pagesById.value.get(first);
    return like ? shownRatio(like) : A4.width / A4.height;
});
</script>

<template>
    <div class="flex flex-col gap-5">
        <UAlert
            v-if="loadError"
            color="error"
            variant="subtle"
            icon="i-lucide-circle-alert"
            :title="errorMessage(loadError)"
        />
        <template v-else-if="scans.data.value && regions.data.value">
            <div v-if="choices.length === 0" class="flex flex-col items-center gap-4">
                <EmptyState icon="i-lucide-crop" :text="t('regions.needScans')" class="w-full" />
                <UButton
                    icon="i-lucide-scan-line"
                    color="neutral"
                    variant="outline"
                    :label="t('regions.toScans')"
                    :to="paths.exam(exam.id, 'scans')"
                />
            </div>
            <template v-else>
                <UTabs
                    v-if="exam.forms.length > 1"
                    v-model="formTab"
                    :items="formTabs"
                    :content="false"
                    variant="link"
                />
                <UAlert
                    v-if="!changeable"
                    color="neutral"
                    variant="subtle"
                    icon="i-lucide-lock"
                    :title="t('regions.readOnly')"
                />

                <div class="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_19rem]">
                    <div class="flex min-w-0 flex-col items-center gap-3">
                        <UTabs
                            v-model="pageTab"
                            :items="pageTabs"
                            :content="false"
                            size="sm"
                            class="w-fit"
                        />
                        <div class="w-full">
                            <UContextMenu :items="menu" :disabled="!changeable">
                                <div class="w-full" @contextmenu="onContextmenu">
                                    <RegionCanvas
                                        v-if="page"
                                        :height="PAGE_HEIGHT"
                                        class="mx-auto"
                                        :page="page"
                                        :regions="canvasRegions"
                                        :selected="selectedKey"
                                        :margin="margin"
                                        :editable="changeable"
                                        :draft="draft?.page === pageNumber ? draft.rect : null"
                                        :draw-over="picked !== null"
                                        :alt="
                                            t('regions.pageAlt', {
                                                copy: choice?.number ?? 0,
                                                n: pageNumber,
                                            })
                                        "
                                        @select="onSelect"
                                        @draw="onDraw"
                                        @change="onChange"
                                    >
                                        <div
                                            v-if="assigning && menuRect"
                                            class="absolute z-20"
                                            :style="menuStyle"
                                        >
                                            <RegionAssignMenu
                                                :options="options"
                                                :suggested="suggested"
                                                :existing="assigning.key !== null"
                                                @choose="choose"
                                                @cancel="cancelDraft"
                                            />
                                        </div>
                                    </RegionCanvas>
                                    <div
                                        v-else
                                        class="mx-auto grid place-items-center rounded-sm border border-dashed border-default p-6 text-center text-sm text-muted"
                                        :style="pageFit(ratio, PAGE_HEIGHT)"
                                    >
                                        {{
                                            t("regions.noPage", {
                                                copy: choice?.number ?? 0,
                                                n: pageNumber,
                                            })
                                        }}
                                    </div>
                                </div>
                            </UContextMenu>
                        </div>
                    </div>

                    <aside class="flex flex-col gap-5 lg:sticky lg:top-0">
                        <UFormField
                            :label="t('regions.shownCopy')"
                            :help="t('regions.shownCopyHelp')"
                        >
                            <USelect v-model="copyId" :items="copyItems" class="w-full" />
                        </UFormField>
                        <p
                            v-if="
                                choice &&
                                pagesPerCopy !== null &&
                                choice.copy.page_ids.length > pagesPerCopy
                            "
                            class="-mt-3 text-sm text-muted"
                        >
                            {{
                                t("regions.extraPages", {
                                    n: choice.copy.page_ids.length,
                                    per: pagesPerCopy,
                                })
                            }}
                        </p>
                        <UTooltip :text="t('regions.aiView.openHelp')">
                            <UButton
                                icon="i-lucide-scan-eye"
                                color="neutral"
                                variant="outline"
                                :label="t('regions.aiView.open')"
                                class="self-start"
                                :disabled="!choice"
                                @click="aiViewOpen = true"
                            />
                        </UTooltip>
                        <USlideover
                            v-model:open="aiViewOpen"
                            :title="t('regions.aiView.title')"
                            :description="
                                t('regions.aiView.description', { copy: choice?.number ?? 0 })
                            "
                            :ui="{ content: 'max-w-2xl' }"
                        >
                            <template #body>
                                <AnswerPreview
                                    :copy-id="choice?.known ? choice.copy.id : null"
                                    :exercises="exercises"
                                    :colors="colors"
                                />
                            </template>
                        </USlideover>

                        <section class="flex flex-col gap-2">
                            <div class="flex items-baseline justify-between gap-2">
                                <SectionTitle>{{ t("regions.exercises") }}</SectionTitle>
                                <span
                                    class="text-sm"
                                    :class="missing > 0 ? 'text-warning' : 'text-success'"
                                    data-missing
                                >
                                    {{
                                        missing > 0
                                            ? t("regions.missing", { n: missing }, missing)
                                            : t("regions.allDrawn")
                                    }}
                                </span>
                            </div>
                            <p class="text-sm text-muted">
                                {{ changeable ? t("regions.pickHelp") : t("regions.listHelp") }}
                            </p>
                            <ul class="flex flex-col gap-1">
                                <li
                                    v-for="option in options"
                                    :key="
                                        option.target.kind === 'answer'
                                            ? option.target.exerciseId
                                            : 'mask'
                                    "
                                >
                                    <button
                                        type="button"
                                        class="flex w-full items-center gap-2.5 rounded-md px-2 py-1.5 text-start text-sm ring-inset transition-colors hover:bg-elevated"
                                        :class="
                                            picked && sameTarget(picked, option.target)
                                                ? 'bg-elevated ring-2 ring-primary'
                                                : ''
                                        "
                                        :aria-pressed="
                                            picked !== null && sameTarget(picked, option.target)
                                        "
                                        :disabled="!changeable"
                                        @click="pick(option.target)"
                                    >
                                        <span
                                            class="size-3.5 shrink-0 rounded-sm ring-1 ring-accented"
                                            :style="{ background: option.color }"
                                        />
                                        <span class="shrink-0 font-semibold text-highlighted">{{
                                            option.label
                                        }}</span>
                                        <span class="min-w-0 truncate text-muted">{{
                                            option.detail
                                        }}</span>
                                        <span class="ms-auto shrink-0 text-xs tabular-nums">
                                            <span v-if="option.missing" class="text-warning">{{
                                                t("regions.noRegion")
                                            }}</span>
                                            <span v-else class="text-dimmed">{{
                                                option.target.kind === "answer"
                                                    ? (counts.get(option.target.exerciseId) ?? 0)
                                                    : masks
                                            }}</span>
                                        </span>
                                    </button>
                                </li>
                            </ul>
                        </section>

                        <div v-if="changeable" class="flex flex-wrap gap-2">
                            <UTooltip
                                :text="
                                    onePageFrom === null
                                        ? t('regions.onePageNotPossible', {
                                              pages: pagesPerCopy ?? 0,
                                              exercises: exercises.length,
                                          })
                                        : t('regions.onePageHelp', { first: onePageFrom })
                                "
                            >
                                <UButton
                                    icon="i-lucide-file-stack"
                                    color="neutral"
                                    variant="outline"
                                    :label="t('regions.onePage')"
                                    :disabled="onePageFrom === null"
                                    @click="onePage"
                                />
                            </UTooltip>
                            <UTooltip :text="t('common.undo')" :kbds="['meta', 'z']">
                                <UButton
                                    icon="i-lucide-undo-2"
                                    color="neutral"
                                    variant="ghost"
                                    :aria-label="t('common.undo')"
                                    :disabled="!edits.canUndo.value"
                                    @click="edits.undo()"
                                />
                            </UTooltip>
                        </div>

                        <ul
                            class="flex flex-col gap-2 border-t border-default pt-4 text-sm text-muted"
                        >
                            <li class="flex gap-2">
                                <span
                                    class="mt-1 h-3 w-4 shrink-0 rounded-[2px] border border-dashed border-current"
                                />
                                {{ t("regions.marginHelp") }}
                            </li>
                            <li v-if="changeable" class="flex gap-2">
                                <UIcon name="i-lucide-keyboard" class="mt-0.5 size-4 shrink-0" />
                                {{ t("regions.keysHelp") }}
                            </li>
                        </ul>
                    </aside>
                </div>
            </template>
        </template>
    </div>
</template>
