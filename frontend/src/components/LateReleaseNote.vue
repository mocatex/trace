<script setup lang="ts">
/**
 * On every step while a late exam is on its way after the release: what the others have is
 * fixed. As long as nothing of the late exam is uploaded, it can still be called off.
 */
import { useToast } from "@nuxt/ui/composables";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";

import type { Exam } from "@/api/exams";
import { backToReleased } from "@/api/pseudonymization";
import { courseArchived, reportsOut, resultsFixed } from "@/examState";
import { errorMessage } from "@/i18n";
import { paths } from "@/router/paths";

const props = defineProps<{ exam: Exam }>();
const emit = defineEmits<{ changed: [] }>();

const { t } = useI18n();
const toast = useToast();
const router = useRouter();

const shown = computed<boolean>(() => reportsOut(props.exam) && !resultsFixed(props.exam));
const canCallOff = computed<boolean>(
    () =>
        props.exam.status === "ingest" &&
        props.exam.progress.copies === props.exam.progress.copies_released &&
        props.exam.progress.uploads_not_ready === 0 &&
        !courseArchived(props.exam.course),
);

const busy = ref<boolean>(false);
async function callOff(): Promise<void> {
    busy.value = true;
    try {
        await backToReleased(props.exam.id);
        await router.push(paths.exam(props.exam.id, "reports"));
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
    } finally {
        busy.value = false;
        emit("changed");
    }
}
</script>

<template>
    <div
        v-if="shown"
        class="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg bg-elevated/60 px-3 py-2 text-sm"
        data-late-release
    >
        <UIcon name="i-lucide-calendar-clock" class="size-4 shrink-0 text-muted" />
        <span class="min-w-0 flex-1 text-toned">{{ t("lateExams.afterRelease") }}</span>
        <UButton
            v-if="canCallOff"
            color="neutral"
            variant="outline"
            size="sm"
            :label="t('lateExams.callOff')"
            :loading="busy"
            data-call-off
            @click="callOff"
        />
    </div>
</template>
