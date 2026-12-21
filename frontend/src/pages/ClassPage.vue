<script setup lang="ts">
import { useI18n } from "vue-i18n";

import { fetchClass } from "@/api/classes";
import { useResource } from "@/composables/useResource";
import { errorMessage } from "@/i18n";

/** One class. For now only its name; courses and students follow in M1.7. */
const props = defineProps<{ id: number }>();

const { t } = useI18n();
const schoolClass = useResource(() => fetchClass(props.id));
</script>

<template>
    <UDashboardPanel>
        <template #header>
            <UDashboardNavbar :title="schoolClass.data.value?.name ?? ''">
                <template #leading>
                    <UButton
                        icon="i-lucide-arrow-left"
                        color="neutral"
                        variant="ghost"
                        to="/classes"
                        :aria-label="t('common.back')"
                    />
                </template>
            </UDashboardNavbar>
        </template>

        <template #body>
            <UAlert
                v-if="schoolClass.error.value"
                color="error"
                variant="subtle"
                :title="errorMessage(schoolClass.error.value)"
            />
            <template v-else-if="schoolClass.data.value">
                <UAlert
                    v-if="schoolClass.data.value.archived_at"
                    color="warning"
                    variant="subtle"
                    icon="i-lucide-archive"
                    :title="t('classes.isArchived')"
                />
                <p class="text-muted">{{ t("classes.pageComingSoon") }}</p>
            </template>
        </template>
    </UDashboardPanel>
</template>
