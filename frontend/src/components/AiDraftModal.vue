<script setup lang="ts">
/**
 * "Draft with AI" for one exercise: an optional marking scheme in the teacher's own words.
 * The AI turns it into the rubric (or drafts one from task and sample solution), in the
 * background; closes with the exercise once started.
 */
import { ref } from "vue";
import { useI18n } from "vue-i18n";

import { requestAiDraft, type Exercise } from "@/api/exercises";
import { errorMessage } from "@/i18n";

const props = defineProps<{ exercise: Exercise }>();
const emit = defineEmits<{ close: [started?: Exercise] }>();
const { t } = useI18n();

const scheme = ref<string>("");
const busy = ref<boolean>(false);
const failure = ref<string>();

async function start(): Promise<void> {
    busy.value = true;
    failure.value = undefined;
    try {
        emit("close", await requestAiDraft(props.exercise.id, scheme.value));
    } catch (caught: unknown) {
        failure.value = errorMessage(caught);
    } finally {
        busy.value = false;
    }
}
</script>

<template>
    <UModal
        :title="t('rubric.draftTitle', { label: exercise.label })"
        :close="{ onClick: () => emit('close') }"
    >
        <template #body>
            <div class="flex flex-col gap-3">
                <UFormField :label="t('rubric.draftScheme')" :hint="t('common.optional')">
                    <UTextarea
                        v-model="scheme"
                        :rows="6"
                        autoresize
                        :maxrows="16"
                        class="w-full"
                        :placeholder="t('rubric.draftSchemePlaceholder')"
                        data-draft-scheme
                    />
                </UFormField>
                <p class="text-sm text-muted">
                    {{ scheme.trim() ? t("rubric.draftFromText") : t("rubric.draftFromTask") }}
                </p>
                <UAlert v-if="failure" color="error" variant="subtle" :title="failure" />
            </div>
        </template>
        <template #footer>
            <div class="flex w-full justify-end gap-2">
                <UButton
                    color="neutral"
                    variant="ghost"
                    :label="t('common.cancel')"
                    @click="emit('close')"
                />
                <UButton
                    icon="i-lucide-sparkles"
                    :label="t('rubric.draftStart')"
                    :loading="busy"
                    data-draft-start
                    @click="start"
                />
            </div>
        </template>
    </UModal>
</template>
