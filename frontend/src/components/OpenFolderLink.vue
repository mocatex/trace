<script setup lang="ts">
/**
 * Sidebar entry that opens TRACE's data folder on the computer; on an exam's pages the exam's
 * scans. Only there once the links are set up (launcher/setup-link).
 */
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";

import { fetchExam } from "@/api/exams";
import { fetchHealth, type DataFolder } from "@/api/health";
import { folderLink } from "@/dataFolder";

const { t } = useI18n();
const route = useRoute();

const folder = ref<DataFolder | null>(null);
onMounted(async () => {
    folder.value = (await fetchHealth())?.data_folder ?? null;
});

const examId = computed<number | undefined>(() => {
    const found = /^\/exams\/(\d+)/.exec(route.path);
    return found ? Number(found[1]) : undefined;
});

/** Names the exam's folder. Until it's there (or if the exam isn't), the data folder opens. */
const examCode = ref<string>();
watch(
    examId,
    async (id) => {
        examCode.value = undefined;
        if (id === undefined) {
            return;
        }
        const code: string | undefined = await fetchExam(id).then(
            (exam) => exam.exam_code,
            () => undefined,
        );
        if (examId.value === id) {
            examCode.value = code;
        }
    },
    { immediate: true },
);
</script>

<template>
    <a
        v-if="folder"
        :href="folderLink(folder, examCode)"
        :title="folder.path"
        class="group flex items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-sm font-medium text-muted transition-colors hover:bg-neutral-500/10 hover:text-highlighted focus-visible:outline-2 focus-visible:outline-primary"
        data-open-folder
    >
        <UIcon
            name="i-lucide-folder-open"
            class="size-5 shrink-0 text-dimmed group-hover:text-muted"
        />
        {{
            t(examId === undefined ? "dataFolder.show" : "dataFolder.showScans", {
                app: t(`dataFolder.app.${folder.system}`),
            })
        }}
    </a>
</template>
