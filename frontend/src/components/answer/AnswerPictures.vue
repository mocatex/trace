<script setup lang="ts">
/** The student's answer as the AI got it: one picture per part. */
import { useI18n } from "vue-i18n";

import type { AnswerResult } from "@/api/grading";

defineProps<{ answer: Pick<AnswerResult, "parts" | "copy_number">; label: string }>();

const { t } = useI18n();
</script>

<template>
    <div class="flex flex-col gap-3">
        <template v-for="(part, i) in answer.parts" :key="i">
            <span v-if="answer.parts.length > 1" class="text-xs text-muted">{{
                t("regions.aiView.part", { n: i + 1, page: part.page })
            }}</span>
            <img
                v-if="part.picture_url"
                :src="part.picture_url"
                class="block w-full rounded-sm bg-white ring-1 ring-default"
                :alt="t('regions.check.alt', { copy: answer.copy_number, label, n: i + 1 })"
            />
            <UBadge
                v-else
                color="error"
                variant="subtle"
                icon="i-lucide-file-x"
                class="self-start"
                :label="t('regions.check.pageMissing', { page: part.page })"
            />
        </template>
    </div>
</template>
