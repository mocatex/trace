<script setup lang="ts">
/**
 * What's left to set up before the first exam, on the Classes page while there are no classes:
 * where exams are stored, the AI's login, the first class.
 */
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import { fetchHealth, type Health } from "@/api/health";

const emit = defineEmits<{ newClass: [] }>();

/** So the download's progress and a login made in another tab show up by themselves. */
const REFRESH_MS = 5_000;

const { t } = useI18n();
const health = ref<Health | null>(null);

type State = "done" | "busy" | "open";
interface Step {
    key: "folder" | "ai" | "class";
    state: State;
    title: string;
    text: string;
}

const steps = computed<Step[]>(() => {
    const found = health.value;
    if (!found) {
        return [];
    }
    const folder = found.data_folder;
    const ai = found.ai;
    const issue = ai?.issue ?? null;
    /** An expiry that is only announced doesn't keep the AI from working. */
    const ready: boolean = ai !== null && (issue === null || issue.kind === "expires_soon");
    const aiState: State = ready ? "done" : issue?.kind === "downloading" ? "busy" : "open";
    const aiText: Record<State, string> = {
        done: t(ai?.provider === "fake" ? "firstSteps.ai.fake" : "firstSteps.ai.done"),
        busy: t("firstSteps.ai.downloading", { progress: issue?.message ?? "" }),
        open: t(issue?.kind === "not_logged_in" ? "firstSteps.ai.login" : "firstSteps.ai.problem"),
    };
    return [
        {
            key: "folder",
            state: folder ? "done" : "open",
            title: t("firstSteps.folder.title"),
            text: folder ? folder.path : t("firstSteps.folder.open"),
        },
        { key: "ai", state: aiState, title: t("firstSteps.ai.title"), text: aiText[aiState] },
        {
            key: "class",
            state: "open",
            title: t("firstSteps.class.title"),
            text: t("firstSteps.class.text"),
        },
    ];
});

const ICONS: Record<State, { name: string; class: string }> = {
    done: { name: "i-lucide-circle-check", class: "text-success" },
    busy: { name: "i-lucide-loader-circle", class: "animate-spin text-primary" },
    open: { name: "i-lucide-circle", class: "text-dimmed" },
};

async function check(): Promise<void> {
    health.value = (await fetchHealth()) ?? health.value; // unreachable for a moment: keep the last
}

let timer: ReturnType<typeof setInterval> | undefined;
onMounted(() => {
    void check();
    timer = setInterval(() => void check(), REFRESH_MS);
});
onUnmounted(() => {
    clearInterval(timer);
});
</script>

<template>
    <section
        v-if="steps.length > 0"
        class="rounded-xl border border-default bg-default"
        aria-labelledby="first-steps"
        data-first-steps
    >
        <h2 id="first-steps" class="px-5 pt-5 pb-1 text-lg font-semibold text-highlighted">
            {{ t("firstSteps.title") }}
        </h2>
        <ol class="divide-y divide-default">
            <li
                v-for="step in steps"
                :key="step.key"
                class="flex items-center gap-4 px-5 py-4"
                :data-step="step.key"
                :data-state="step.state"
            >
                <UIcon
                    :name="ICONS[step.state].name"
                    :class="['size-6 shrink-0', ICONS[step.state].class]"
                    :aria-label="t(`firstSteps.state.${step.state}`)"
                    role="img"
                />
                <div class="min-w-0 flex-1">
                    <p class="font-medium text-highlighted">{{ step.title }}</p>
                    <p class="text-sm break-words text-muted">{{ step.text }}</p>
                </div>
                <UButton
                    v-if="step.key === 'class'"
                    icon="i-lucide-plus"
                    :label="t('classes.new')"
                    @click="emit('newClass')"
                />
                <UButton
                    v-else-if="step.state === 'open'"
                    color="neutral"
                    variant="outline"
                    :to="step.key === 'ai' ? '/settings/ai' : '/settings/general'"
                    :label="t(`firstSteps.${step.key}.button`)"
                />
            </li>
        </ol>
    </section>
</template>
