<script setup lang="ts">
/**
 * The exam's uploaded PDFs: what each is (class stack or one student, its variant), its pages,
 * and what became of it (how many copies, how it was split). While TRACE prepares the pages,
 * the job's progress is shown above (with pause and cancel). An upload can be deleted once
 * it's prepared (confirm, then 10 seconds to undo).
 */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import { deleteUploads, type ScanUpload } from "@/api/scans";
import JobProgress from "@/components/JobProgress.vue";
import { useUndo } from "@/composables/useUndo";
import { processingJobs } from "@/scans";

const props = defineProps<{
    uploads: ScanUpload[];
    /** The exam's variants by form id; empty for a class exam. */
    variants: Map<number, string>;
    /** Copies made from each upload, by upload id. */
    copyCounts: Map<number, number>;
    /** Per upload: how many of its copies have AI grades. */
    gradedCounts: Map<number, number>;
    /** Uploads with a copy whose report is out: they stay. */
    released: ReadonlySet<number>;
    changeable: boolean;
    /** Load the scans again, e.g. after a job finished or an upload was deleted. */
    reload: () => Promise<void>;
}>();
const { t } = useI18n();
const undo = useUndo();

const jobs = computed(() => processingJobs(props.uploads));

function jobTitle(uploads: ScanUpload[]): string {
    const names: string =
        uploads.length === 1
            ? (uploads[0]?.original_name ?? "")
            : t("scans.uploadList.filesN", { n: uploads.length });
    return t("scans.uploadList.job", { names });
}

function variantLabel(upload: ScanUpload): string | null {
    if (props.variants.size === 0) {
        return null;
    }
    return upload.form_id === null
        ? t("scans.uploadList.mixed")
        : (props.variants.get(upload.form_id) ?? null);
}

function result(upload: ScanUpload): string {
    if (upload.split_method === null) {
        return "";
    }
    const copies: number = props.copyCounts.get(upload.id) ?? 0;
    return t(`scans.uploadList.split.${upload.split_method}`, { n: copies }, copies);
}

/** Why it can't be deleted; undefined: it can. */
function blocked(upload: ScanUpload): string | undefined {
    if (props.released.has(upload.id)) {
        return t("scans.uploadList.released");
    }
    return upload.status === "processing" ? t("scans.uploadList.deleteBlocked") : undefined;
}

async function remove(upload: ScanUpload): Promise<void> {
    const graded: number = props.gradedCounts.get(upload.id) ?? 0;
    const text: string = t("scans.uploadList.confirmText", { names: upload.original_name }, 1);
    await undo.deleteLater({
        kind: "upload",
        ids: [upload.id],
        confirm: {
            title: t("scans.uploadList.confirmTitle", 1),
            description: graded > 0 ? `${text} ${t("gradeLoss.upload", graded)}` : text,
            confirmLabel: t("scans.uploadList.confirmButton", 1),
        },
        done: t("scans.uploadList.deleted", { n: 1 }, 1),
        run: (ids) => deleteUploads(ids, graded > 0),
        after: props.reload,
    });
}
</script>

<template>
    <div class="flex flex-col gap-3">
        <JobProgress
            v-for="job in jobs"
            :key="job.jobId"
            :job-id="job.jobId"
            :title="jobTitle(job.uploads)"
            @finished="reload"
        />
        <ul
            class="divide-y divide-default overflow-hidden rounded-xl border border-default bg-default"
        >
            <li
                v-for="upload in uploads"
                :key="upload.id"
                class="flex items-center gap-3 px-4 py-2.5"
                data-upload
            >
                <UIcon name="i-lucide-file-text" class="size-5 shrink-0 text-muted" />
                <div class="flex min-w-0 flex-1 flex-col">
                    <div class="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
                        <span class="truncate font-medium text-highlighted">{{
                            upload.original_name
                        }}</span>
                        <UBadge
                            :label="
                                upload.kind === 'stack'
                                    ? t('scans.uploadList.stack')
                                    : t('scans.uploadList.perStudent')
                            "
                            color="neutral"
                            variant="soft"
                            size="sm"
                        />
                        <UBadge
                            v-if="variantLabel(upload) !== null"
                            :label="variantLabel(upload) ?? ''"
                            color="neutral"
                            variant="outline"
                            size="sm"
                        />
                    </div>
                    <p class="text-sm text-muted">
                        <span class="tabular-nums">{{
                            t("scans.summary.pages", { n: upload.page_count }, upload.page_count)
                        }}</span>
                        <template v-if="upload.status === 'ready'">
                            · {{ result(upload) }}
                        </template>
                        <span v-else-if="upload.status === 'processing'" class="text-info">
                            · {{ t("scans.uploadList.processing") }}
                        </span>
                        <span v-else class="text-error">
                            · {{ t("scans.uploadList.stopped") }}
                        </span>
                    </p>
                </div>
                <UTooltip v-if="changeable" :text="blocked(upload) ?? t('common.delete')">
                    <UButton
                        icon="i-lucide-trash-2"
                        color="neutral"
                        variant="ghost"
                        :aria-label="t('common.delete')"
                        :disabled="blocked(upload) !== undefined"
                        @click="remove(upload)"
                    />
                </UTooltip>
            </li>
        </ul>
    </div>
</template>
