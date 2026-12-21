<script setup lang="ts">
import { useI18n } from "vue-i18n";

import { fetchClass } from "@/api/classes";
import AppPage from "@/components/AppPage.vue";
import EmptyState from "@/components/EmptyState.vue";
import PageHeader from "@/components/PageHeader.vue";
import { useResource } from "@/composables/useResource";
import { errorMessage } from "@/i18n";
import { KINDS } from "@/kinds";

/** One class. For now only its name; courses and students follow in M1.8. */
const props = defineProps<{ id: number }>();

const { t } = useI18n();
const schoolClass = useResource(() => fetchClass(props.id));
</script>

<template>
    <AppPage>
        <UAlert
            v-if="schoolClass.error.value"
            color="error"
            variant="subtle"
            :title="errorMessage(schoolClass.error.value)"
        />
        <template v-else-if="schoolClass.data.value">
            <PageHeader
                kind="class"
                :title="schoolClass.data.value.name"
                :trail="[
                    { label: t('nav.classes'), to: '/classes', icon: KINDS.class.icon },
                    { label: schoolClass.data.value.name },
                ]"
            >
                <template #badges>
                    <UBadge
                        v-if="schoolClass.data.value.archived_at"
                        :label="t('common.archivedBadge')"
                        color="neutral"
                        variant="subtle"
                    />
                </template>
            </PageHeader>
            <UAlert
                v-if="schoolClass.data.value.archived_at"
                color="warning"
                variant="subtle"
                icon="i-lucide-archive"
                :title="t('classes.isArchived')"
            />
            <EmptyState icon="i-lucide-hammer" :text="t('classes.pageComingSoon')" />
        </template>
    </AppPage>
</template>
