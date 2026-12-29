<script setup lang="ts">
/**
 * The region editor: where each answer is on a copy's pages, and what the AI must not see
 * (masks), drawn once per form (variant) on a scanned copy. Any copy can be shown, to check
 * that the regions fit; one page at a time.
 *
 * Two views: "Draw regions" (this editor) and "Check all copies" (AnswerGrid: one exercise's
 * answer from every copy). The editor changes the form's template ("All copies") or only the
 * shown copy's own regions ("Only copy N"): moving a template region there replaces it for
 * that copy, a drag adds an extra region (an extra sheet, a name in the margin).
 *
 * Drawing: drag on the page; a small menu suggests the next exercise without a region, Enter
 * takes it. With an exercise or Mask picked in the list, every drag draws one for it right
 * away, also over other regions. Regions are moved and resized with the mouse, changed with
 * Enter or a right-click, deleted with Backspace. Every change is saved at once; Cmd/Ctrl+Z
 * undoes it (and the toast's Undo, except after a move or resize).
 */
import type { ContextMenuItem, SelectItem, TabsItem } from "@nuxt/ui";
import { useToast } from "@nuxt/ui/composables";
import { useEventListener } from "@vueuse/core";
import { computed, nextTick, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";

import type { Exam, ExamForm, ExerciseSummary } from "@/api/exams";
import { fetchRegions, type Regions } from "@/api/regions";
import { fetchScans, type ScanPage, type Scans } from "@/api/scans";
import AnswerGrid from "@/components/AnswerGrid.vue";
import AnswerPreview from "@/components/AnswerPreview.vue";
import EmptyState from "@/components/EmptyState.vue";
import InfoLabel from "@/components/InfoLabel.vue";
import InfoTip from "@/components/InfoTip.vue";
import ReadOnlyLine from "@/components/ReadOnlyLine.vue";
import RegionAssignMenu, { type AssignOption } from "@/components/RegionAssignMenu.vue";
import RegionCanvas, { type CanvasRegion } from "@/components/RegionCanvas.vue";
import RegionTargetList from "@/components/RegionTargetList.vue";
import { useRegionEdits, type Scope } from "@/composables/useRegionEdits";
import { useResource } from "@/composables/useResource";
import { courseArchived, formsInUse, reportsOut } from "@/examState";
import { errorMessage } from "@/i18n";
import {
    answerParts,
    applyingRegions,
    copiesOfForm,
    countBy,
    exerciseColor,
    fieldsOf,
    firstCopy,
    marginOf,
    MASK_COLOR,
    NAME_COLOR,
    asNameBox,
    placeNameBox,
    menuPlacement,
    onePagePerExercise,
    onePageStart,
    pageFit,
    sameTarget,
    suggestedTarget,
    takenOver,
    targetOf,
    withReplacement,
    type Applying,
    type CopyChoice,
    type EditRegion,
    type Rect,
    type Target,
} from "@/regions";
import { paths } from "@/router/paths";
import { A4, shownRatio } from "@/scans";
import { SWITCH_UI } from "@/switches";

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
const scansOpen = computed<boolean>(
    () => props.exam.status === "ingest" && !courseArchived(props.exam.course),
);
const toast = useToast();

/** "draw": the region editor; "check": one exercise's answer from every copy. */
const view = ref<"draw" | "check">("draw");
/** The grid's exercise, kept while a copy is fixed. */
const checkedExerciseId = ref<number>();
/** "template": changes apply to every copy of the form; "copy": only to the shown copy. */
const scope = ref<"template" | "copy">("template");

// ---- The form (variant), the copy and the page shown ----

/** Without a variant in preparation for a late exam: it has no copy to draw on yet. */
const forms = computed<ExamForm[]>(() => formsInUse(props.exam));
const chosenFormId = ref<number>();
const form = computed<ExamForm | undefined>(
    () => forms.value.find((f) => f.id === chosenFormId.value) ?? forms.value[0],
);
const exercises = computed<ExerciseSummary[]>(() => form.value?.exercises ?? []);

/** Opened by a link to one exercise's check (`?check=<exercise id>`, from the Grading step's
 * warnings): that exercise's answers from every copy. */
function openLinkedCheck(exerciseId: number): void {
    const owner: ExamForm | undefined = forms.value.find((f) =>
        f.exercises.some((e) => e.id === exerciseId),
    );
    if (owner) {
        chosenFormId.value = owner.id;
        checkedExerciseId.value = exerciseId;
        view.value = "check";
    }
}
openLinkedCheck(Number(useRoute().query.check));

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

/** Only the shown copy's regions change (its variant must be known). */
const copyScope = computed<boolean>(() => scope.value === "copy" && choice.value?.known === true);
/** Whose regions a change is about. */
const editScope = computed<Scope | undefined>(() => {
    if (form.value === undefined) {
        return undefined;
    }
    return copyScope.value && choice.value
        ? { kind: "copy", id: choice.value.copy.id }
        : { kind: "form", id: form.value.id };
});

/** Copies whose report is out. */
const releasedCopies = computed<Set<number>>(
    () => new Set((scans.data.value?.copies ?? []).filter((c) => c.released).map((c) => c.id)),
);
/** The regions shown are fixed, as a report is out: the template's once it's any copy's. */
const fixed = computed<boolean>(() =>
    copyScope.value && choice.value
        ? releasedCopies.value.has(choice.value.copy.id)
        : form.value?.released === true,
);
const changeable = computed<boolean>(() => scansOpen.value && !fixed.value);
/** Why nothing can change here. */
const readOnlyText = computed<string>(() => {
    if (courseArchived(props.exam.course)) {
        return t("exams.archivedReadOnly");
    }
    if (!scansOpen.value) {
        return t("exams.readOnly");
    }
    return t(copyScope.value ? "regions.fixedCopy" : "regions.fixedForm");
});

/** Each copy's number in the exam, as on the Scans step. */
const numbers = computed<Map<number, number>>(
    () => new Map((scans.data.value?.copies ?? []).map((copy, index) => [copy.id, index + 1])),
);
const unknownVariant = computed<number>(
    () => (scans.data.value?.copies ?? []).filter((copy) => copy.form_id === null).length,
);
/** How many regions of their own the copies have. */
const ownCounts = computed<Map<number, number>>(() =>
    countBy(regions.data.value?.regions ?? [], (region) => region.submission_id),
);

const pageNumber = ref<number>(1);
/** As printed: the exam's pages per copy; a late variant may be longer than the class exam. */
const printedPages = computed<number>(() =>
    Math.max(
        pagesPerCopy.value ?? 1,
        ...(form.value?.added_late
            ? choices.value.filter((c) => c.known).map((c) => c.copy.page_ids.length)
            : []),
    ),
);
/** The pages to draw on: a copy's own regions may also go on its extra sheet. */
const pageCount = computed<number>(() => {
    const printed: number = printedPages.value;
    return copyScope.value && choice.value
        ? Math.max(printed, choice.value.copy.page_ids.length)
        : printed;
});
watch(pageCount, (count) => {
    pageNumber.value = Math.min(pageNumber.value, count);
});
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
    if (next >= 1 && next <= pageCount.value) {
        pageNumber.value = next;
    }
}

const formTabs = computed<TabsItem[]>(() =>
    forms.value.map((f) => ({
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

const viewTabs = computed<TabsItem[]>(() => [
    { label: t("regions.view.draw"), value: "draw", icon: "i-lucide-square-dashed-mouse-pointer" },
    { label: t("regions.view.check"), value: "check", icon: "i-lucide-layout-grid" },
]);
const viewTab = computed<string>({
    get: () => view.value,
    set: (value) => {
        view.value = value === "check" ? "check" : "draw";
    },
});
const scopeTabs = computed<TabsItem[]>(() => [
    { label: t("regions.scope.all"), value: "template", icon: "i-lucide-files" },
    {
        label: t("regions.scope.copy", { copy: choice.value?.number ?? 0 }),
        value: "copy",
        icon: "i-lucide-pin",
        disabled: choice.value?.known !== true,
    },
]);
const scopeTab = computed<string>({
    get: () => (copyScope.value ? "copy" : "template"),
    set: (value) => {
        scope.value = value === "copy" ? "copy" : "template";
    },
});

const copyItems = computed<SelectItem[]>(() =>
    choices.value.map((c) => ({
        label: c.known
            ? t("regions.copy", { n: c.number })
            : t("regions.copyUnknownVariant", { n: c.number }),
        value: c.copy.id,
        description:
            [
                c.copy.page_ids.length === pagesPerCopy.value
                    ? null
                    : t("regions.copyPages", { n: c.copy.page_ids.length }, c.copy.page_ids.length),
                ownCounts.value.has(c.copy.id) ? t("regions.scope.hasOwn") : null,
            ]
                .filter((part) => part !== null)
                .join(" · ") || undefined,
    })),
);

/** Opens on the first variant without any region: that's the one to do (e.g. a late one); and,
 * once reports are out, on the late exam's copy. */
const stopChoosing = watch(
    [scans.data, regions.data],
    ([loaded, drawn]) => {
        if (loaded === undefined || drawn === undefined) {
            return;
        }
        chosenFormId.value ??= forms.value.find(
            (f) =>
                loaded.copies.some((copy) => copy.form_id === f.id) &&
                !drawn.regions.some((r) => r.form_id === f.id && r.submission_id === null),
        )?.id;
        if (reportsOut(props.exam)) {
            const late = loaded.copies.find((copy) => !copy.released && copy.form_id !== null);
            chosenFormId.value ??= late?.form_id ?? undefined;
            chosenCopyId.value ??= late?.id;
        }
        stopChoosing();
    },
    { flush: "post" },
);

// ---- The form's regions, as shown ----

interface Shown {
    region: EditRegion;
    /** A copy's own region ("only this copy"). */
    own: boolean;
    key: string;
    label: string;
    description: string;
    color: string;
}

const templateRegions = computed<EditRegion[]>(() =>
    form.value ? edits.shown({ kind: "form", id: form.value.id }) : [],
);
const ownRegions = computed<EditRegion[]>(() =>
    editScope.value?.kind === "copy" ? edits.shown(editScope.value) : [],
);
/** The regions that apply: the template's, and in "only this copy" the copy's own, which
 * replace template regions or add to them. */
const applying = computed<Applying[]>(() =>
    applyingRegions(templateRegions.value, ownRegions.value),
);
const formRegions = computed<EditRegion[]>(() => applying.value.map((a) => a.region));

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
    const parts = answerParts(formRegions.value);
    return applying.value.map(({ region, own }, index) => {
        const key: string = region.id === null ? `new-${String(index)}` : `r${String(region.id)}`;
        if (region.exercise_id === null) {
            const name: boolean = region.kind === "name";
            return {
                region,
                own,
                key,
                label: name ? t("regions.name") : t("regions.mask"),
                description: name ? t("regions.name") : t("regions.mask"),
                color: name ? NAME_COLOR : MASK_COLOR,
            };
        }
        const label: string = labels.value.get(region.exercise_id) ?? "?";
        const { part, total } = parts.get(region) ?? { part: 1, total: 1 };
        return {
            region,
            own,
            key,
            label: total > 1 ? `${label} · ${String(part)}/${String(total)}` : label,
            description:
                total > 1
                    ? t("regions.describePart", { label, part, total })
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
            kind: s.region.kind,
            own: s.own,
        })),
);

const onPage = computed<Map<number, number>>(() =>
    countBy(formRegions.value, (region) => region.page),
);
const pageTabs = computed<TabsItem[]>(() =>
    Array.from({ length: pageCount.value }, (_, index) => {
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

const counts = computed<Map<number, number>>(() =>
    countBy(formRegions.value, (region) => region.exercise_id),
);
const masks = computed<number>(() => formRegions.value.filter((r) => r.kind === "mask").length);
const names = computed<number>(() => formRegions.value.filter((r) => r.kind === "name").length);
/** The template's name box: a copy's own name box replaces it ("only this copy"). */
const templateName = computed<number | null>(
    () => templateRegions.value.find((r) => r.kind === "name")?.id ?? null,
);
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

watch([() => form.value?.id, pageNumber, () => choice.value?.copy.id, scope, view], () => {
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
        target: { kind: "name" },
        label: t("regions.name"),
        detail: t("regions.nameDetail"),
        color: NAME_COLOR,
        missing: names.value === 0,
    },
    {
        target: { kind: "mask" },
        label: t("regions.mask"),
        detail: t("regions.maskDetail"),
        color: MASK_COLOR,
        missing: false,
    },
]);
/** For changing a region's target: in "only this copy" not the name box (a copy's own name
 * box only moves the template's, drawn with "Name" picked). */
const reassignOptions = computed<AssignOption[]>(() =>
    copyScope.value ? options.value.filter((o) => o.target.kind !== "name") : options.value,
);

const suggested = computed<Target>(() => {
    if (assigning.value?.key && selected.value) {
        return targetOf(selected.value.region); // changing a region: its own target first
    }
    return suggestedTarget(picked.value, exercises.value, formRegions.value);
});

function whatFor(target: Target): string {
    if (target.kind !== "answer") {
        return target.kind === "name" ? t("regions.name") : t("regions.mask");
    }
    return t("regions.describe", { label: labels.value.get(target.exerciseId) ?? "?" });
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

/** Saves a drawn region for `target` (in "only this copy" an extra one of the copy) and
 * selects it. */
async function addRegion(target: Target, drawn: { rect: Rect; page: number }): Promise<void> {
    const where: Scope | undefined = editScope.value;
    if (where === undefined) {
        return;
    }
    const replaces: number | null = where.kind === "copy" ? templateName.value : null;
    const added: number[] = await edits.change(drawnLabel(target, where), where, (list) =>
        target.kind === "name"
            ? placeNameBox(list, { ...drawn.rect, page: drawn.page }, replaces)
            : [
                  ...list,
                  {
                      id: null,
                      replaces_id: null,
                      ...fieldsOf(target),
                      page: drawn.page,
                      ...drawn.rect,
                  },
              ],
    );
    if (added[0] !== undefined) {
        selectedKey.value = `r${String(added[0])}`;
    }
}

function drawnLabel(target: Target, where: Scope): string {
    if (target.kind === "name") {
        const moved: boolean =
            edits.shown(where).some((r) => r.kind === "name") ||
            (where.kind === "copy" && templateName.value !== null);
        return moved ? t("regions.nameMoved") : t("regions.nameDrawn");
    }
    return target.kind === "mask"
        ? t("regions.maskDrawn")
        : t("regions.drawn", { what: whatFor(target) });
}

/** Whatever's open in the menu gets the target. */
async function choose(target: Target): Promise<void> {
    const open = assigning.value;
    if (open === null) {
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

/** Whether a region's exercise may change here: not a template region in "only this copy",
 * and not a copy's replacement of one (it keeps its exercise). */
function reassignable(region: Shown): boolean {
    return !copyScope.value || (region.own && region.region.replaces_id === null);
}

function reassign(key: string, target: Target): void {
    const region: Shown | undefined = shownRegions.value.find((s) => s.key === key);
    const id: number | null = region?.region.id ?? null;
    const where: Scope | undefined = editScope.value;
    if (region === undefined || id === null || where === undefined || !reassignable(region)) {
        return;
    }
    if (target.kind === "name" && where.kind === "copy") {
        return; // a copy's own name box only moves the template's (reassignOptions)
    }
    const labelsFor: Record<Target["kind"], string> = {
        mask: t("regions.nowMask"),
        name: t("regions.nowName"),
        answer: t("regions.nowFor", { what: whatFor(target) }),
    };
    void edits.change(labelsFor[target.kind], where, (list) => {
        if (!list.some((r) => r.id === id)) {
            return null;
        }
        return target.kind === "name"
            ? asNameBox(list, id)
            : list.map((r) => (r.id === id ? { ...r, ...fieldsOf(target) } : r));
    });
}

function onChange(key: string, rect: Rect): void {
    const region: Shown | undefined = shownRegions.value.find((s) => s.key === key);
    const id: number | null = region?.region.id ?? null;
    const where: Scope | undefined = editScope.value;
    if (region === undefined || id === null || where === undefined) {
        return;
    }
    if (where.kind === "copy" && !region.own) {
        replaceForCopy(where, region.region, rect);
        return;
    }
    void edits.change(
        t("regions.changed"),
        where,
        (list) =>
            list.some((r) => r.id === id)
                ? list.map((r) => (r.id === id ? { ...r, ...rect } : r))
                : null,
        { note: true }, // saved at once: no Undo button needed (Cmd+Z still undoes it)
    );
}

/** A template region moved or resized in "only this copy": the copy's own region replaces
 * it, with the same exercise; the template stays as it is for the other copies. */
function replaceForCopy(where: Scope, template: EditRegion, rect: Rect): void {
    void edits
        .change(
            t("regions.scope.changedForCopy", { copy: choice.value?.number ?? 0 }),
            where,
            (list) => withReplacement(list, template, rect),
            { note: true },
        )
        .then((added) => {
            if (added[0] !== undefined) {
                selectedKey.value = `r${String(added[0])}`;
            }
        });
}

function deleteSelected(): void {
    const region: Shown | undefined = selected.value;
    const id: number | null = region?.region.id ?? null;
    const where: Scope | undefined = editScope.value;
    if (region === undefined || id === null || where === undefined) {
        return;
    }
    if (where.kind === "copy" && !region.own) {
        toast.add({
            title: t("regions.scope.fromTemplate"),
            icon: "i-lucide-info",
            duration: 4000,
        });
        return;
    }
    selectedKey.value = null;
    void edits.change(
        region.region.replaces_id === null ? t("regions.deleted") : t("regions.scope.backOne"),
        where,
        (list) => (list.some((r) => r.id === id) ? list.filter((r) => r.id !== id) : null),
    );
}

/** "Back to the template": the copy's own regions all go. */
function resetCopy(): void {
    const where: Scope | undefined = editScope.value;
    if (where?.kind !== "copy") {
        return;
    }
    selectedKey.value = null;
    void edits.change(
        t("regions.scope.resetDone", { copy: choice.value?.number ?? 0 }),
        where,
        (list) => (list.length > 0 ? [] : null),
    );
}

/** From the grid: fix one copy's regions, its answer to the checked exercise selected. */
async function openCopy(copy: number, startPage: number): Promise<void> {
    view.value = "draw";
    scope.value = "copy";
    chosenCopyId.value = copy;
    pageNumber.value = startPage;
    picked.value = null;
    await nextTick(); // after the watch that clears the selection when the copy changes
    const exerciseId: number | undefined = checkedExerciseId.value ?? exercises.value[0]?.id;
    selectedKey.value =
        shownRegions.value.find(
            (s) => s.region.exercise_id === exerciseId && s.region.page === startPage,
        )?.key ?? null;
}

// ---- "One page per exercise" ----

const onePageFrom = computed<number | null>(() =>
    onePageStart(exercises.value.length, pagesPerCopy.value),
);

function onePage(): void {
    const formId: number | undefined = form.value?.id;
    if (formId === undefined || onePageFrom.value === null || copyScope.value) {
        return;
    }
    cancelDraft();
    selectedKey.value = null;
    void edits.change(
        t("regions.onePageDone", { n: exercises.value.length }, exercises.value.length),
        { kind: "form", id: formId },
        (list) => onePagePerExercise(exercises.value, pagesPerCopy.value, list),
    );
}

// ---- Taking over another variant's regions ----

/** A variant with regions, to start this one from while it has none. */
const takeOverFrom = computed<ExamForm | undefined>(() =>
    form.value && !copyScope.value && templateRegions.value.length === 0
        ? forms.value.find(
              (f) => f.id !== form.value?.id && edits.shown({ kind: "form", id: f.id }).length > 0,
          )
        : undefined,
);

/** Its regions, by exercise number, then this variant's to adjust (Undo takes them away). */
function takeOver(from: ExamForm): void {
    const to: ExamForm | undefined = form.value;
    if (to === undefined) {
        return;
    }
    const pages: number = Math.max(0, ...choices.value.map((c) => c.copy.page_ids.length));
    const taken: EditRegion[] | null = takenOver(
        edits.shown({ kind: "form", id: from.id }),
        from.exercises,
        to.exercises,
        pages,
    );
    if (taken === null) {
        toast.add({ title: t("regions.takeOver.nothing"), icon: "i-lucide-info" });
        return;
    }
    cancelDraft();
    void edits.change(
        t("regions.takeOver.done", { label: from.label ?? "" }),
        { kind: "form", id: to.id },
        (list) => (list.length === 0 ? taken : null),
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

const menuStyle = computed<Record<string, string>>(() =>
    menuRect.value === null ? {} : menuPlacement(menuRect.value),
);

// ---- Right-click and keys ----

const menu = computed<ContextMenuItem[][]>(() => {
    if (!changeable.value) {
        return [];
    }
    const region: Shown | undefined = selected.value;
    if (region === undefined) {
        return [
            [
                copyScope.value
                    ? {
                          label: t("regions.scope.reset"),
                          icon: "i-lucide-rotate-ccw",
                          disabled: ownRegions.value.length === 0,
                          onSelect: resetCopy,
                      }
                    : {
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
    if (copyScope.value && !region.own) {
        return [
            [{ label: t("regions.scope.fromTemplate"), icon: "i-lucide-info", disabled: true }],
            [
                {
                    label: t("regions.scope.editAll"),
                    icon: "i-lucide-files",
                    onSelect: () => {
                        scope.value = "template";
                    },
                },
            ],
        ];
    }
    if (copyScope.value && region.region.replaces_id !== null) {
        return [
            [
                {
                    label: t("regions.scope.backOne"),
                    icon: "i-lucide-rotate-ccw",
                    kbds: ["backspace"],
                    onSelect: deleteSelected,
                },
            ],
        ];
    }
    const current: Target = targetOf(region.region);
    return [
        reassignOptions.value.map((option) => ({
            label:
                option.target.kind === "answer"
                    ? t("regions.describe", { label: option.label })
                    : option.label,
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
    if (view.value !== "draw") {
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
    } else if (
        event.key === "Enter" &&
        selected.value &&
        reassignable(selected.value) &&
        changeable.value &&
        !onButton
    ) {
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
            <UTabs
                v-if="choices.length === 0 && forms.length > 1"
                v-model="formTab"
                :items="formTabs"
                :content="false"
                variant="link"
            />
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
                <div class="flex flex-wrap items-center gap-x-6 gap-y-3">
                    <UTabs
                        v-model="viewTab"
                        :items="viewTabs"
                        :content="false"
                        variant="pill"
                        color="neutral"
                        :ui="SWITCH_UI"
                        :aria-label="t('regions.view.label')"
                        data-view
                    />
                    <UTabs
                        v-if="forms.length > 1"
                        v-model="formTab"
                        :items="formTabs"
                        :content="false"
                        variant="link"
                    />
                </div>
                <ReadOnlyLine
                    v-if="view === 'check' ? !scansOpen : !changeable"
                    :text="readOnlyText"
                />

                <UAlert
                    v-if="changeable && view === 'draw' && takeOverFrom"
                    color="neutral"
                    variant="subtle"
                    icon="i-lucide-copy"
                    :title="t('regions.takeOver.title', { label: form?.label ?? '' })"
                    :description="
                        t('regions.takeOver.description', { from: takeOverFrom.label ?? '' })
                    "
                    orientation="horizontal"
                    :actions="[
                        {
                            label: t('regions.takeOver.action', {
                                label: takeOverFrom.label ?? '',
                            }),
                            color: 'neutral',
                            variant: 'outline',
                            onClick: () => {
                                if (takeOverFrom) {
                                    takeOver(takeOverFrom);
                                }
                            },
                        },
                    ]"
                    data-take-over
                />

                <AnswerGrid
                    v-if="view === 'check'"
                    :key="form?.id"
                    v-model:exercise-id="checkedExerciseId"
                    :exercises="exercises"
                    :colors="colors"
                    :numbers="numbers"
                    :unknown="unknownVariant"
                    :editable="scansOpen"
                    :released="releasedCopies"
                    @open="openCopy"
                />
                <div v-else class="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_19rem]">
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
                                                :options="
                                                    assigning.key !== null
                                                        ? reassignOptions
                                                        : options
                                                "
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
                        <UFormField>
                            <template #label>
                                <InfoLabel
                                    :label="t('regions.shownCopy')"
                                    :info="t('regions.shownCopyHelp')"
                                />
                            </template>
                            <USelect v-model="copyId" :items="copyItems" class="w-full" />
                        </UFormField>
                        <p
                            v-if="
                                choice &&
                                pagesPerCopy !== null &&
                                choice.copy.page_ids.length > printedPages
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
                        <section class="flex flex-col gap-2" data-scope>
                            <div class="flex items-center gap-2">
                                <UTabs
                                    v-model="scopeTab"
                                    :items="scopeTabs"
                                    :content="false"
                                    variant="pill"
                                    color="neutral"
                                    size="sm"
                                    :ui="SWITCH_UI"
                                    :aria-label="t('regions.scope.label')"
                                />
                                <InfoTip
                                    :text="
                                        copyScope
                                            ? t('regions.scope.copyHelp', {
                                                  copy: choice?.number ?? 0,
                                              })
                                            : t('regions.scope.templateHelp')
                                    "
                                />
                            </div>
                            <UButton
                                v-if="copyScope && changeable && ownRegions.length > 0"
                                icon="i-lucide-rotate-ccw"
                                color="neutral"
                                variant="outline"
                                size="sm"
                                class="self-start"
                                :label="t('regions.scope.reset')"
                                @click="resetCopy"
                            />
                        </section>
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
                                    :editable="changeable"
                                />
                            </template>
                        </USlideover>

                        <RegionTargetList
                            :options="options"
                            :picked="picked"
                            :counts="counts"
                            :hidden="{ mask: masks, name: names }"
                            :missing="missing"
                            :changeable="changeable"
                            @pick="pick"
                        />

                        <div v-if="changeable" class="flex flex-wrap gap-2">
                            <UTooltip
                                v-if="!copyScope"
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
