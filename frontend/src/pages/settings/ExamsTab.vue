<script setup lang="ts">
/** Settings → New exams: what a new exam starts with. Stored in TRACE (not the browser) and
 * saved on every change; each exam can change its own copy in its settings. */
import { watchDebounced } from "@vueuse/core";
import { onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import type { ExamSettings } from "@/api/exams";
import { fetchExamDefaults, saveExamDefaults } from "@/api/settings";
import ExamGradingFields from "@/components/ExamGradingFields.vue";
import SavedNote from "@/components/SavedNote.vue";
import SettingsSection from "@/components/SettingsSection.vue";
import { errorMessage } from "@/i18n";

const { t } = useI18n();

const defaults = ref<ExamSettings>();
const saved = ref<boolean>(false);
const error = ref<string>();

onMounted(async () => {
    try {
        defaults.value = await fetchExamDefaults();
    } catch (caught: unknown) {
        error.value = errorMessage(caught);
    }
});

watchDebounced(
    defaults,
    async (value, previous) => {
        if (!value || !previous) {
            return; // the first load is no change
        }
        try {
            await saveExamDefaults(value);
            saved.value = true;
            error.value = undefined;
        } catch (caught: unknown) {
            saved.value = false;
            error.value = errorMessage(caught);
        }
    },
    { debounce: 400 },
);
</script>

<template>
    <div class="rounded-xl border border-default bg-default">
        <SettingsSection
            :title="t('settings.examDefaults')"
            :info="t('settings.examDefaultsInfo')"
            icon="i-lucide-file-text"
        >
            <template #aside><SavedNote v-if="saved" /></template>
            <UAlert v-if="error" color="error" variant="subtle" :title="error" />
            <ExamGradingFields v-if="defaults" v-model="defaults" />
        </SettingsSection>
    </div>
</template>
