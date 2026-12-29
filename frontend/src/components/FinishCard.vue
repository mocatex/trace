<script setup lang="ts">
/**
 * The end of an exam (spec §4.9): what still holds it up, what is worth a look first (students
 * can still contest, reports not sent), and the button that makes the final reports.
 */
import { useToast } from "@nuxt/ui/composables";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import type { Exam } from "@/api/exams";
import { finishExam } from "@/api/final";
import type { Vetoes } from "@/api/vetoes";
import { useConfirm } from "@/composables/useConfirm";
import { useFormat } from "@/composables/useFormat";
import { errorMessage } from "@/i18n";

const props = defineProps<{ exam: Exam; vetoes: Vetoes }>();
const emit = defineEmits<{ finished: [] }>();

const { t } = useI18n();
const format = useFormat();
const toast = useToast();
const confirm = useConfirm();

const missing = computed<string[]>(() => {
    const count = (state: Vetoes["items"][number]["state"]): number =>
        props.vetoes.items.filter((item) => item.state === state).length;
    const open: number = count("open");
    return [
        ...(props.exam.status === "released" ? [] : [t("final.lateExam")]),
        ...(open > 0 ? [t("final.open", { n: open }, open)] : []),
        ...(open === 0 && count("regraded") > 0 ? [t("final.notCompared")] : []),
    ];
});

const two = (n: number): string => String(n).padStart(2, "0");
/** "2027-01-15", by the clock here. */
function today(): string {
    const now = new Date();
    return `${String(now.getFullYear())}-${two(now.getMonth() + 1)}-${two(now.getDate())}`;
}
const hints = computed<string[]>(() => {
    const until: string | null = props.vetoes.contest_until;
    const unsent: number = props.exam.progress.reports_to_send;
    return [
        ...(until === null ? [t("final.noDeadline")] : []),
        ...(until !== null && until >= today()
            ? [t("final.deadlineAhead", { date: format.date(until) })]
            : []),
        ...(unsent > 0 ? [t("final.unsent", { n: unsent }, unsent)] : []),
    ];
});

const busy = ref<boolean>(false);
async function finish(): Promise<void> {
    const sure: boolean = await confirm({
        title: t("final.finishTitle"),
        description: t("final.finishText"),
        confirmLabel: t("final.finish"),
    });
    if (!sure || busy.value) {
        return;
    }
    busy.value = true;
    try {
        await finishExam(props.exam.id);
        toast.add({ title: t("final.finished"), icon: "i-lucide-check" });
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
    } finally {
        busy.value = false;
        emit("finished"); // also after an error: something changed meanwhile
    }
}
</script>

<template>
    <section
        class="flex flex-wrap items-center gap-x-6 gap-y-3 rounded-xl p-5 ring-1 ring-default"
        data-finish-card
    >
        <div class="flex min-w-64 flex-1 flex-col gap-1">
            <p class="text-lg font-semibold text-highlighted">{{ t("final.title") }}</p>
            <p class="text-sm text-muted">{{ t("final.help") }}</p>
            <ul v-if="missing.length + hints.length > 0" class="mt-2 flex flex-col gap-1 text-sm">
                <li
                    v-for="line in missing"
                    :key="line"
                    class="flex items-start gap-2 text-toned"
                    data-missing
                >
                    <UIcon name="i-lucide-circle-dot" class="mt-0.5 size-4 shrink-0" />{{ line }}
                </li>
                <li
                    v-for="line in hints"
                    :key="line"
                    class="flex items-start gap-2 text-warning"
                    data-hint
                >
                    <UIcon name="i-lucide-triangle-alert" class="mt-0.5 size-4 shrink-0" />{{
                        line
                    }}
                </li>
            </ul>
        </div>
        <UButton
            size="lg"
            icon="i-lucide-flag"
            :label="t('final.finish')"
            :loading="busy"
            :disabled="missing.length > 0"
            data-finish
            @click="finish"
        />
    </section>
</template>
