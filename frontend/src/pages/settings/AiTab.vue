<script setup lang="ts">
/**
 * Settings → AI: the provider TRACE grades with, in parts that share its state: Connection
 * (login, last call, check), Models (grading, preparing), Usage (windows, paid extra usage),
 * Self-test (does it still work the way TRACE expects); for the fake grader only its options. The sidebar's AI warning links here.
 */
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import { fetchAi, type Ai } from "@/api/ai";
import AiConnection from "@/components/ai/AiConnection.vue";
import AiModels from "@/components/ai/AiModels.vue";
import AiSelfTest from "@/components/ai/AiSelfTest.vue";
import AiUsage from "@/components/ai/AiUsage.vue";
import FakeGraderOptions from "@/components/ai/FakeGraderOptions.vue";
import SettingsSection from "@/components/SettingsSection.vue";
import { errorMessage } from "@/i18n";

const { t } = useI18n();

const ai = ref<Ai>();
const loadError = ref<string>();

/** Models and usage only for a real provider that runs here. */
const real = computed<boolean>(() => !!ai.value && ai.value.provider !== "fake");

onMounted(async () => {
    try {
        ai.value = await fetchAi();
    } catch (error: unknown) {
        loadError.value = errorMessage(error);
    }
});

function changed(found: Ai): void {
    ai.value = found;
}
</script>

<template>
    <UAlert v-if="loadError" color="error" variant="subtle" :title="loadError" />
    <div
        v-if="ai"
        class="divide-y divide-default rounded-xl border border-default bg-default"
        data-ai-tab
    >
        <AiConnection :ai="ai" @changed="changed" />
        <AiModels v-if="real && ai.available" :ai="ai" @changed="changed" />
        <AiUsage v-if="real && ai.available && ai.claude_code" :ai="ai" @changed="changed" />
        <AiSelfTest v-if="ai.can_self_test" :ai="ai" @changed="changed" />
        <SettingsSection
            v-if="ai.fake"
            :title="t('ai.fake.title')"
            :info="t('ai.fake.info')"
            icon="i-lucide-flask-conical"
        >
            <FakeGraderOptions :fake="ai.fake" @changed="changed" />
        </SettingsSection>
    </div>
</template>
