<script setup lang="ts">
/**
 * An answer's "Grade again": how it's going (waiting, paused, failed), the form with the note
 * to send along, and the note the answer has. The panel sends (composables/useRegrades.ts).
 */
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import type { AnswerDetail } from "@/api/grading";
import InfoTip from "@/components/InfoTip.vue";
import { useJobState } from "@/composables/useJobState";
import { isRegrading } from "@/composables/useRegrades";

const props = defineProps<{ detail: AnswerDetail; sending: boolean; locked?: boolean }>();
/** The form is open. */
const editing = defineModel<boolean>("editing", { required: true });
const emit = defineEmits<{ send: [note: string]; remove: [] }>();

const { t } = useI18n();
const jobState = useJobState();

const text = ref<string>("");
watch(editing, (open) => {
    if (open) {
        text.value = props.detail.note ?? "";
    }
});

const regrading = computed<boolean>(() => isRegrading(props.detail));
/** Being graded right now; else it waits for its turn or is paused. */
const working = computed<boolean>(() => props.detail.regrading?.status === "running");
const stateLine = computed<string>(() => {
    const job: AnswerDetail["regrading"] = props.detail.regrading;
    if (job === null || job.status === "running") {
        return t("notes.regrading");
    }
    return job.status === "queued"
        ? t("notes.queued")
        : t("notes.waiting", { state: jobState.line(job) });
});
</script>

<template>
    <p v-if="regrading" class="flex items-center gap-2 text-sm text-muted" data-regrading>
        <UIcon
            :name="working ? 'i-lucide-loader-circle' : 'i-lucide-hourglass'"
            class="size-4 shrink-0"
            :class="{ 'animate-spin': working }"
        />
        {{ stateLine }}
    </p>
    <UAlert
        v-else-if="detail.regrading?.status === 'failed'"
        color="error"
        variant="subtle"
        icon="i-lucide-circle-x"
        :title="t('notes.failed')"
        :description="detail.regrading.error ?? undefined"
        data-regrade-failed
    />

    <form
        v-if="editing"
        class="flex flex-col gap-3 rounded-lg p-3 ring-1 ring-default"
        data-note-form
        @submit.prevent="emit('send', text)"
    >
        <UFormField :label="t('notes.label')" :hint="t('common.optional')" :help="t('notes.help')">
            <UTextarea
                v-model="text"
                :rows="3"
                :maxlength="2000"
                autofocus
                :placeholder="t('notes.placeholder')"
                class="w-full"
                data-note-text
            />
        </UFormField>
        <div class="flex justify-end gap-2">
            <UButton
                color="neutral"
                variant="ghost"
                :label="t('common.cancel')"
                @click="editing = false"
            />
            <UButton
                type="submit"
                icon="i-lucide-refresh-cw"
                :label="t('notes.gradeAgain')"
                :loading="sending"
                data-send-again
            />
        </div>
    </form>
    <div
        v-else-if="detail.note"
        class="flex flex-col gap-1 rounded-lg bg-elevated/50 p-3 text-sm"
        data-note
    >
        <div class="flex items-center gap-2">
            <UIcon name="i-lucide-message-square-text" class="size-4 text-muted" />
            <span class="font-medium text-highlighted">{{ t("notes.yours") }}</span>
            <InfoTip :text="t('notes.info')" />
            <UButton
                v-if="!locked"
                class="ms-auto"
                size="xs"
                color="neutral"
                variant="ghost"
                icon="i-lucide-pencil"
                :label="t('common.edit')"
                :disabled="sending || regrading"
                @click="editing = true"
            />
            <UButton
                v-if="!locked"
                size="xs"
                color="neutral"
                variant="ghost"
                icon="i-lucide-x"
                :label="t('notes.remove')"
                :disabled="sending || regrading"
                data-remove-note
                @click="emit('remove')"
            />
        </div>
        <p class="whitespace-pre-wrap">{{ detail.note }}</p>
        <p class="text-xs text-muted" data-note-used>
            {{
                detail.grade?.teacher_context === detail.note ? t("notes.used") : t("notes.notUsed")
            }}
        </p>
    </div>
</template>
