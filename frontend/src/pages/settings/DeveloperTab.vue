<script setup lang="ts">
/** Settings → Developer (only while TRACE runs on data-dev/): a demo job, to try pause, resume,
 * cancel and scheduled starts. Without data-dev/ the tab isn't offered. */
import { useToast } from "@nuxt/ui/composables";
import { onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import { fetchActiveJobs, startDemoJob, type Job } from "@/api/jobs";
import JobProgress from "@/components/JobProgress.vue";
import SettingsSection from "@/components/SettingsSection.vue";
import { errorMessage } from "@/i18n";

const { t } = useI18n();
const toast = useToast();

const demoJobId = ref<number>();
const DEMO_COUNT = 30;

onMounted(async () => {
    const active: Job[] = await fetchActiveJobs();
    demoJobId.value = active.find((job) => job.type === "demo")?.id; // after a reload
});

function inMinutes(minutes: number): string {
    return new Date(Date.now() + minutes * 60_000).toISOString();
}

/** Now, or in 1 minute with an end time 1 minute later (to see both happen). */
async function startDemo(scheduled: boolean): Promise<void> {
    try {
        const job: Job = await startDemoJob({
            count: DEMO_COUNT,
            seconds: 1,
            start_at: scheduled ? inMinutes(1) : null,
            end_at: scheduled ? inMinutes(2) : null,
        });
        demoJobId.value = job.id;
    } catch (caught: unknown) {
        toast.add({ title: errorMessage(caught), color: "error", icon: "i-lucide-circle-alert" });
    }
}
</script>

<template>
    <div class="rounded-xl border border-default bg-default">
        <SettingsSection
            :title="t('settings.devTools')"
            :hint="t('settings.devToolsHint')"
            icon="i-lucide-wrench"
        >
            <div class="flex flex-col gap-1">
                <div class="flex flex-wrap gap-2">
                    <UButton
                        :label="t('settings.demoNow')"
                        icon="i-lucide-play"
                        @click="startDemo(false)"
                    />
                    <UButton
                        :label="t('settings.demoScheduled')"
                        icon="i-lucide-calendar-clock"
                        color="neutral"
                        variant="outline"
                        @click="startDemo(true)"
                    />
                </div>
                <p class="text-sm text-muted">{{ t("settings.demoScheduledHint") }}</p>
            </div>
            <JobProgress
                v-if="demoJobId !== undefined"
                :key="demoJobId"
                :job-id="demoJobId"
                :title="t('settings.demoTitle', { count: DEMO_COUNT })"
            />
        </SettingsSection>
    </div>
</template>
