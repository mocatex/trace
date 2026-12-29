<script setup lang="ts">
/**
 * The Scans step once the scans have started: a summary with the warnings, the uploaded PDFs
 * (with the progress while TRACE prepares their pages), and the page strip with the copies,
 * which the teacher can change by hand (ScanStripEditor).
 * PDFs dropped anywhere on the page open the upload dialog with them.
 */
import type { TabsItem } from "@nuxt/ui";
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { useEventListener, useLocalStorage } from "@vueuse/core";
import { computed, nextTick, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute, useRouter } from "vue-router";

import type { Exam } from "@/api/exams";
import {
    checkTurnedPages,
    fetchScans,
    setPagesPerCopy,
    type ScanCopy,
    type ScanPage,
    type Scans,
    type ScanUpload,
} from "@/api/scans";
import EmptyState from "@/components/EmptyState.vue";
import PointsInput from "@/components/PointsInput.vue";
import ScanPageViewer, {
    type ViewerActions,
    type ViewerPage,
} from "@/components/ScanPageViewer.vue";
import type { StripSize } from "@/components/ScanStrip.vue";
import ScanStripEditor from "@/components/ScanStripEditor.vue";
import ScanUploadModal from "@/components/ScanUploadModal.vue";
import ScanUploads from "@/components/ScanUploads.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import { useFewerPages } from "@/composables/useFewerPages";
import { draggingFiles } from "@/composables/useFileDropGuard";
import { useGradeLoss } from "@/composables/useGradeLoss";
import { useResource } from "@/composables/useResource";
import { useUndo } from "@/composables/useUndo";
import { courseArchived, reportsOut } from "@/examState";
import { errorMessage } from "@/i18n";
import { MAX_PAGES_PER_COPY, stripGroups, validPagesPerCopy, type StripGroup } from "@/scans";
import { SWITCH_UI } from "@/switches";

const props = defineProps<{ exam: Exam }>();
defineSlots<{
    /** Beside "Upload scans", e.g. "Back to setup"; `hasScans`: something is uploaded. */
    actions(props: { hasScans: boolean }): unknown;
}>();
const { t } = useI18n();
const toast = useToast();
const overlay = useOverlay();
const undo = useUndo();

const scans = useResource<Scans>(() => fetchScans(props.exam.id));
/** Copies and uploads may have changed: the step bar shows how far the scans are. */
const emit = defineEmits<{ changed: [] }>();
watch(scans.data, () => {
    emit("changed");
});

/** Uploading and changing: while the scans come in, unless the class or module is archived. */
const changeable = computed<boolean>(
    () => props.exam.status === "ingest" && !courseArchived(props.exam.course),
);

/** The variants by form id ("A", "B"); empty for a class exam. */
const variants = computed<Map<number, string>>(() =>
    props.exam.forms.length > 1
        ? new Map(props.exam.forms.map((form) => [form.id, form.label ?? ""]))
        : new Map(),
);

// ---- What is shown: uploads waiting to be deleted are hidden at once ----

const uploads = computed<ScanUpload[]>(() =>
    undo.withoutPending("upload", scans.data.value?.uploads ?? []),
);
/** The strip shows the pages of prepared uploads only; the others show their progress. */
const pages = computed<ScanPage[]>(() => {
    const ready = new Set<number>(
        uploads.value.filter((u) => u.status === "ready").map((u) => u.id),
    );
    return (scans.data.value?.pages ?? []).filter((page) => ready.has(page.upload_id));
});
const copies = computed<ScanCopy[]>(() => {
    const shown = new Set<number | null>(pages.value.map((page) => page.copy_id));
    return (scans.data.value?.copies ?? []).filter((copy) => shown.has(copy.id));
});
/** Set-aside pages can be hidden in the strip (remembered in the browser). */
const showSetAside = useLocalStorage<boolean>("trace-strip-set-aside", true);
const groups = computed<StripGroup[]>(() =>
    stripGroups(
        showSetAside.value ? pages.value : pages.value.filter((page) => !page.set_aside),
        copies.value,
    ),
);
const uploadNames = computed<Map<number, string>>(
    () => new Map(uploads.value.map((u) => [u.id, u.original_name])),
);
const copyCounts = computed<Map<number, number>>(() => {
    const byUpload = new Map<number, Set<number>>();
    for (const page of pages.value) {
        if (page.copy_id !== null) {
            const set: Set<number> = byUpload.get(page.upload_id) ?? new Set<number>();
            set.add(page.copy_id);
            byUpload.set(page.upload_id, set);
        }
    }
    return new Map([...byUpload].map(([id, set]) => [id, set.size]));
});
/** Per upload: how many of its copies have AI grades (deleting it deletes those too). */
const gradedCounts = computed<Map<number, number>>(() => {
    const graded = new Set<number>(
        (scans.data.value?.copies ?? []).filter((c) => c.graded).map((c) => c.id),
    );
    const byUpload = new Map<number, Set<number>>();
    for (const page of pages.value) {
        if (page.copy_id !== null && graded.has(page.copy_id)) {
            const set: Set<number> = byUpload.get(page.upload_id) ?? new Set<number>();
            set.add(page.copy_id);
            byUpload.set(page.upload_id, set);
        }
    }
    return new Map([...byUpload].map(([id, set]) => [id, set.size]));
});
/** Uploads with a copy whose report is out. */
const releasedUploads = computed<Set<number>>(() => {
    const released = new Set<number>(
        (scans.data.value?.copies ?? []).filter((c) => c.released).map((c) => c.id),
    );
    return new Set(
        pages.value
            .filter((page) => page.copy_id !== null && released.has(page.copy_id))
            .map((page) => page.upload_id),
    );
});
/** A copy's number in the strip ("Copy 3"), from its id. */
function copyNumber(copyId: number): number | undefined {
    const index: number = scans.data.value?.copies.findIndex((c) => c.id === copyId) ?? -1;
    return index >= 0 ? index + 1 : undefined;
}

const setAside = computed<number>(() => pages.value.filter((p) => p.set_aside).length);
const turned = computed<ScanPage[]>(() => pages.value.filter((p) => p.auto_rotated));
const pagesPerCopy = computed<number | null>(() => scans.data.value?.pages_per_copy ?? null);

// ---- Warnings ----

const copyNumbers = computed<Map<number, number>>(
    () => new Map(copies.value.map((copy, index) => [copy.id, index + 1])),
);

/** The copies without the printed number of pages (the backend's warning). */
const oddCopies = computed<Set<number>>(
    () => new Set(scans.data.value?.warnings.find((w) => w.code === "copy_page_count")?.ids ?? []),
);

/** Those of them shown in the strip: their number and page count. */
const offCopies = computed<{ id: number; number: number; pages: number }[]>(() => {
    const counted = new Map<number, number>(); // a copy in several runs has the same count in each
    for (const group of groups.value) {
        if (group.copy && oddCopies.value.has(group.copy.id)) {
            counted.set(group.copy.id, group.counted);
        }
    }
    return [...counted]
        .map(([id, n]) => ({ id, number: copyNumbers.value.get(id) ?? 0, pages: n }))
        .toSorted((a, b) => a.number - b.number);
});

const countWarning = computed<string | null>(() => {
    const data: Scans | undefined = scans.data.value;
    const warning = data?.warnings.find((w) => w.code !== "copy_page_count");
    if (!data || !warning) {
        return null;
    }
    const key: string =
        warning.code === "fewer_copies"
            ? "scans.warnings.fewerCopies"
            : "scans.warnings.moreCopies";
    return t(key, { n: warning.count, students: data.students }, warning.count);
});

/** The teacher looked at the pages TRACE turned: their hint goes. */
async function turnedChecked(): Promise<void> {
    try {
        scans.data.value = await checkTurnedPages(props.exam.id);
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
    }
}

/** Scroll to a copy or page in the strip and let it blink once. */
async function show(elementId: string): Promise<void> {
    await nextTick();
    const element: HTMLElement | null = document.getElementById(elementId);
    element?.scrollIntoView({ behavior: "smooth", block: "center" });
    element?.animate(
        [{ boxShadow: "0 0 0 4px var(--ui-primary)" }, { boxShadow: "0 0 0 0 transparent" }],
        { duration: 1400, easing: "ease-out" },
    );
}

// ---- Pages per copy ----

const fewerPages = useFewerPages();
const gradeLoss = useGradeLoss();
const changingPages = ref<boolean>(false);
const newPagesPerCopy = ref<number | null>(null);
const savingPages = ref<boolean>(false);

function startChangingPages(open: boolean): void {
    changingPages.value = open;
    if (open) {
        newPagesPerCopy.value = pagesPerCopy.value;
    }
}

async function savePagesPerCopy(): Promise<void> {
    const value: number | null = newPagesPerCopy.value;
    if (!validPagesPerCopy(value) || savingPages.value) {
        return;
    }
    savingPages.value = true;
    try {
        // Regions on pages that go, then graded copies split again: each asked before.
        const changed: Scans | undefined = await fewerPages(value, (dropRegions) =>
            gradeLoss.send(
                (deleteGrades) => setPagesPerCopy(props.exam.id, value, dropRegions, deleteGrades),
                copyNumber,
            ),
        );
        if (changed === undefined) {
            return; // the teacher kept the regions or the grades
        }
        scans.data.value = changed;
        changingPages.value = false;
        toast.add({ title: t("scans.summary.changed"), icon: "i-lucide-check" });
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
    } finally {
        savingPages.value = false;
    }
}

// ---- Uploading: the button, or PDFs dropped anywhere on the page ----

const uploading = ref<boolean>(false);
const dropping = ref<boolean>(false);

async function openUpload(files?: File[], lateForm?: number): Promise<void> {
    if (!changeable.value || uploading.value) {
        return;
    }
    uploading.value = true;
    try {
        const dialog = overlay.create(ScanUploadModal, { destroyOnClose: true });
        const result: Scans | undefined = await dialog.open({
            examId: props.exam.id,
            variants: [...variants.value].map(([id, label]) => ({ id, label })),
            askPagesPerCopy: uploads.value.length === 0,
            pagesPerCopy: pagesPerCopy.value,
            files,
            lateForm,
        }).result;
        if (result) {
            scans.data.value = result;
            const n: number = result.uploads.filter((u) => u.status === "processing").length;
            toast.add({ title: t("scans.modal.uploaded", { n }, n), icon: "i-lucide-upload" });
        }
    } finally {
        uploading.value = false;
    }
}

/** Opened by "Upload the scan" of a late exam (`?late=<form id>`): the dialog comes up, once. */
const route = useRoute();
const router = useRouter();
const lateForm = Number(route.query.late);
const stopLate = watch(
    scans.data,
    async (loaded) => {
        if (loaded === undefined || !lateForm) {
            return;
        }
        stopLate();
        await router.replace({ query: {} });
        await openUpload(undefined, lateForm);
    },
    { flush: "post" },
);

// On the window, so a drop anywhere counts; and a drop is never opened by the browser, which
// would leave TRACE. While the dialog is open, it takes the files itself.
useEventListener(window, "dragover", (event: DragEvent) => {
    if (draggingFiles(event)) {
        event.preventDefault();
        dropping.value = changeable.value && !uploading.value;
    }
});
useEventListener(window, "dragleave", (event: DragEvent) => {
    if (event.relatedTarget === null) {
        dropping.value = false; // left the window
    }
});
useEventListener(window, "drop", (event: DragEvent) => {
    if (!draggingFiles(event)) {
        return;
    }
    event.preventDefault();
    dropping.value = false;
    if (!uploading.value) {
        void openUpload(Array.from(event.dataTransfer?.files ?? []));
    }
});

// ---- The strip: page size and the large view ----

const size = useLocalStorage<StripSize>("trace-strip-size", "m");
const sizes = computed<TabsItem[]>(() => [
    { label: "S", value: "s", "aria-label": t("scans.strip.small") },
    { label: "M", value: "m", "aria-label": t("scans.strip.medium") },
    { label: "L", value: "l", "aria-label": t("scans.strip.large") },
]);

const viewerPages = computed<ViewerPage[]>(() =>
    groups.value.flatMap((group) =>
        group.pages.map((item) => ({
            page: item.page,
            title:
                group.number !== null && item.place !== null
                    ? `${t("scans.strip.copy", { n: group.number })} · ${t("scans.strip.pageOf", { n: item.place, total: group.counted })}`
                    : item.page.empty
                      ? t("scans.strip.setAsideEmpty")
                      : t("scans.strip.setAside"),
            description: t("scans.strip.pdfPage", {
                name: uploadNames.value.get(item.page.upload_id) ?? "",
                n: item.page.source_index + 1,
            }),
        })),
    ),
);

/** The large view reads the pages again after every change (a page turned there turns). */
function openPage(pageId: number, actions?: ViewerActions): void {
    void overlay
        .create(ScanPageViewer, { destroyOnClose: true })
        .open({ pages: () => viewerPages.value, startId: pageId, actions }).result;
}
</script>

<template>
    <div class="relative flex flex-col gap-6">
        <div class="flex flex-wrap items-center justify-between gap-3">
            <div
                v-if="pages.length > 0"
                class="flex flex-wrap items-center gap-x-2 gap-y-1 text-toned tabular-nums"
                data-summary
            >
                <span class="font-semibold text-highlighted">{{
                    t("scans.summary.copies", { n: copies.length }, copies.length)
                }}</span>
                <span class="text-dimmed">·</span>
                <span>{{ t("scans.summary.pages", { n: pages.length }, pages.length) }}</span>
                <template v-if="setAside > 0">
                    <span class="text-dimmed">·</span>
                    <span>{{ t("scans.summary.setAside", { n: setAside }) }}</span>
                </template>
                <template v-if="turned.length > 0">
                    <span class="text-dimmed">·</span>
                    <span>{{ t("scans.summary.turned", { n: turned.length }) }}</span>
                </template>
            </div>
            <SectionTitle v-else>{{ t("scans.uploads") }}</SectionTitle>
            <div class="flex flex-wrap items-center gap-2">
                <slot name="actions" :has-scans="uploads.length > 0" />
                <UButton
                    v-if="changeable"
                    icon="i-lucide-upload"
                    :label="t('scans.upload')"
                    @click="openUpload()"
                />
            </div>
        </div>

        <div
            v-if="pagesPerCopy !== null && uploads.length > 0"
            class="-mt-3 flex flex-wrap items-center gap-2 text-sm text-muted"
        >
            <UIcon name="i-lucide-files" class="size-4" />
            <span data-pages-per-copy>{{
                t("scans.summary.pagesPerCopy", { n: pagesPerCopy }, pagesPerCopy)
            }}</span>
            <UPopover
                v-if="changeable && !reportsOut(exam)"
                :open="changingPages"
                @update:open="startChangingPages"
            >
                <UButton
                    :label="t('scans.summary.change')"
                    color="neutral"
                    variant="link"
                    size="sm"
                    class="px-0"
                />
                <template #content>
                    <form class="flex w-72 flex-col gap-3 p-4" @submit.prevent="savePagesPerCopy">
                        <UFormField
                            :label="t('scans.summary.changeTitle')"
                            :help="t('scans.summary.changeHelp')"
                        >
                            <PointsInput
                                v-model="newPagesPerCopy"
                                :step="1"
                                :min="1"
                                :max="MAX_PAGES_PER_COPY"
                            />
                        </UFormField>
                        <div class="flex justify-end gap-2">
                            <UButton
                                color="neutral"
                                variant="ghost"
                                size="sm"
                                :label="t('common.cancel')"
                                @click="changingPages = false"
                            />
                            <UButton
                                type="submit"
                                size="sm"
                                :label="t('common.save')"
                                :loading="savingPages"
                                :disabled="
                                    !validPagesPerCopy(newPagesPerCopy) ||
                                    newPagesPerCopy === pagesPerCopy
                                "
                            />
                        </div>
                    </form>
                </template>
            </UPopover>
        </div>

        <div
            v-if="offCopies.length > 0 || countWarning || turned.length > 0"
            class="flex flex-col gap-2"
            data-warnings
        >
            <div
                v-if="offCopies.length > 0"
                class="flex items-start gap-2.5 rounded-lg border border-warning/30 bg-warning/5 px-4 py-3 text-sm"
                data-warning="copy_page_count"
            >
                <UIcon name="i-lucide-triangle-alert" class="mt-0.5 size-4 shrink-0 text-warning" />
                <p class="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span class="text-highlighted">{{
                        t("scans.warnings.copyPageCount", { expected: pagesPerCopy ?? 0 })
                    }}</span>
                    <UButton
                        v-for="copy in offCopies"
                        :key="copy.id"
                        :label="`${t('scans.strip.copy', { n: copy.number })} (${t('scans.strip.otherPageCount', { n: copy.pages }, copy.pages)})`"
                        color="warning"
                        variant="soft"
                        size="xs"
                        @click="show(`scan-copy-${String(copy.id)}`)"
                    />
                </p>
            </div>
            <div
                v-if="countWarning"
                class="flex items-start gap-2.5 rounded-lg border border-warning/30 bg-warning/5 px-4 py-3 text-sm text-highlighted"
                data-warning="copies"
            >
                <UIcon name="i-lucide-users" class="mt-0.5 size-4 shrink-0 text-warning" />
                <p>{{ countWarning }}</p>
            </div>
            <div
                v-if="turned.length > 0"
                class="flex items-start gap-2.5 rounded-lg border border-info/30 bg-info/5 px-4 py-3 text-sm text-highlighted"
                data-warning="turned"
            >
                <UIcon name="i-lucide-rotate-cw" class="mt-0.5 size-4 shrink-0 text-info" />
                <p class="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span>{{
                        t("scans.warnings.turned", { n: turned.length }, turned.length)
                    }}</span>
                    <UButton
                        :label="t('scans.warnings.show')"
                        color="info"
                        variant="soft"
                        size="xs"
                        @click="show(`scan-page-${String(turned[0]?.id ?? 0)}`)"
                    />
                    <UButton
                        v-if="changeable"
                        :label="t('scans.warnings.looksRight')"
                        icon="i-lucide-check"
                        color="info"
                        variant="ghost"
                        size="xs"
                        data-turned-checked
                        @click="turnedChecked"
                    />
                </p>
            </div>
        </div>

        <UAlert
            v-if="scans.error.value"
            color="error"
            variant="subtle"
            icon="i-lucide-circle-alert"
            :title="errorMessage(scans.error.value)"
            :actions="[{ label: t('common.retry'), onClick: () => void scans.reload() }]"
        />

        <template v-else-if="scans.data.value && uploads.length === 0">
            <button
                v-if="changeable"
                type="button"
                class="flex cursor-pointer flex-col items-center gap-3 rounded-xl border-2 border-dashed border-accented px-6 py-12 text-center text-muted transition-colors hover:border-primary hover:bg-primary/5 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
                data-upload-zone
                @click="openUpload()"
            >
                <span class="flex size-12 items-center justify-center rounded-full bg-primary/10">
                    <UIcon name="i-lucide-file-up" class="size-6 text-primary" />
                </span>
                <span class="font-semibold text-highlighted">{{ t("scans.upload") }}</span>
                <span>{{ t("scans.uploadZone") }}</span>
            </button>
            <EmptyState v-else icon="i-lucide-file-up" :text="t('scans.noScansYet')" />
        </template>

        <section v-if="uploads.length > 0" class="flex flex-col gap-3">
            <SectionTitle :count="uploads.length">{{ t("scans.uploadList.title") }}</SectionTitle>
            <ScanUploads
                :uploads="uploads"
                :variants="variants"
                :copy-counts="copyCounts"
                :graded-counts="gradedCounts"
                :released="releasedUploads"
                :changeable="changeable"
                :reload="scans.reload"
            />
        </section>

        <section v-if="groups.length > 0" class="flex flex-col gap-3">
            <div class="flex flex-wrap items-center justify-between gap-3">
                <SectionTitle :count="copies.length">{{ t("scans.strip.title") }}</SectionTitle>
                <div class="flex flex-wrap items-center gap-4">
                    <USwitch
                        v-if="setAside > 0"
                        v-model="showSetAside"
                        :label="t('scans.strip.showSetAside', { n: setAside })"
                        size="sm"
                        data-show-set-aside
                    />
                    <UTabs
                        v-model="size"
                        :items="sizes"
                        :content="false"
                        variant="pill"
                        color="neutral"
                        size="sm"
                        :ui="SWITCH_UI"
                        :aria-label="t('scans.strip.size')"
                    />
                </div>
            </div>
            <ScanStripEditor
                :exam-id="exam.id"
                :scans="scans"
                :groups="groups"
                :pages-per-copy="pagesPerCopy"
                :odd-copies="oddCopies"
                :variants="variants"
                :upload-names="uploadNames"
                :size="size"
                :editable="changeable"
                @open="openPage"
            />
        </section>

        <Teleport to="body">
            <div
                v-if="dropping"
                class="pointer-events-none fixed inset-3 z-50 grid place-items-center rounded-2xl border-2 border-dashed border-primary bg-primary/10 backdrop-blur-[1px]"
                data-drop-overlay
            >
                <div
                    class="flex items-center gap-3 rounded-xl bg-default px-5 py-3 font-medium text-highlighted shadow-lg"
                >
                    <UIcon name="i-lucide-file-up" class="size-5 text-primary" />
                    {{ t("scans.dropHere") }}
                </div>
            </div>
        </Teleport>
    </div>
</template>
