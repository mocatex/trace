<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import { fetchCourse } from "@/api/courses";
import AppPage from "@/components/AppPage.vue";
import EmptyState from "@/components/EmptyState.vue";
import LinkCard from "@/components/LinkCard.vue";
import PageHeader from "@/components/PageHeader.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import { useResource } from "@/composables/useResource";
import { errorMessage } from "@/i18n";
import { KINDS } from "@/kinds";
import { paths } from "@/router/paths";

/** One course. For now only what it is; its exams follow in M2. */
const props = defineProps<{ id: number }>();

const { t } = useI18n();
const course = useResource(() => fetchCourse(props.id));

/** E.g. "m319 · INF23a · HS26". */
const title = computed<string>(() => {
    const c = course.data.value;
    return c ? `${c.module.code} · ${c.school_class.name} · ${c.term}` : "";
});
</script>

<template>
    <AppPage>
        <UAlert
            v-if="course.error.value"
            color="error"
            variant="subtle"
            :title="errorMessage(course.error.value)"
        />
        <template v-else-if="course.data.value">
            <PageHeader
                kind="course"
                :title="`${course.data.value.module.code} · ${course.data.value.school_class.name}`"
                :subtitle="course.data.value.module.name"
                :trail="[
                    { label: t('nav.courses'), to: '/courses', icon: KINDS.course.icon },
                    { label: title },
                ]"
            >
                <template #badges>
                    <UBadge
                        :label="course.data.value.term"
                        color="neutral"
                        variant="subtle"
                        size="lg"
                    />
                </template>
            </PageHeader>
            <div class="grid gap-3 sm:grid-cols-2">
                <LinkCard
                    kind="class"
                    :to="paths.class(course.data.value.school_class.id)"
                    :prefix="t('courses.class')"
                    :title="course.data.value.school_class.name"
                    :note="
                        course.data.value.school_class.archived_at
                            ? t('common.archivedBadge')
                            : null
                    "
                />
                <LinkCard
                    kind="module"
                    :to="paths.module(course.data.value.module.id)"
                    :prefix="t('courses.module')"
                    :title="course.data.value.module.code"
                    :subtitle="course.data.value.module.name"
                    :note="course.data.value.module.archived_at ? t('common.archivedBadge') : null"
                />
            </div>
            <section class="flex flex-col gap-3">
                <SectionTitle>{{ t("nav.exams") }}</SectionTitle>
                <EmptyState icon="i-lucide-file-plus" :text="t('courses.pageComingSoon')" />
            </section>
        </template>
    </AppPage>
</template>
