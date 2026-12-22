<script setup lang="ts">
/**
 * The courses below an expanded class or module row: each one a card that opens its course
 * page. Below a class it names the module, below a module the class.
 */
import { useI18n } from "vue-i18n";

import type { Course } from "@/api/courses";
import LinkCard from "@/components/LinkCard.vue";
import { useResource } from "@/composables/useResource";
import { errorMessage } from "@/i18n";
import { paths } from "@/router/paths";

const props = defineProps<{
    load: () => Promise<Course[]>;
    /** What to name besides the term: the module (below a class) or the class. */
    show: "module" | "class";
}>();

const { t } = useI18n();
const courses = useResource(props.load);
</script>

<template>
    <p v-if="courses.loading.value && !courses.data.value" class="text-muted">
        {{ t("common.loading") }}
    </p>
    <p v-else-if="courses.error.value" class="text-error">
        {{ errorMessage(courses.error.value) }}
    </p>
    <p v-else-if="courses.data.value?.length === 0" class="text-muted">
        {{ t("courses.none") }}
    </p>
    <ul v-else class="grid gap-2 py-1 sm:grid-cols-2 2xl:grid-cols-3">
        <li v-for="course in courses.data.value" :key="course.id">
            <LinkCard
                v-if="show === 'module'"
                :to="paths.course(course.id)"
                kind="course"
                :prefix="t('courses.module')"
                :title="course.module.code"
                :subtitle="course.module.name"
                :badge="course.term"
            />
            <LinkCard
                v-else
                :to="paths.course(course.id)"
                kind="course"
                :prefix="t('courses.class')"
                :title="course.school_class.name"
                :note="course.school_class.archived_at ? t('common.archivedBadge') : null"
                :badge="course.term"
            />
        </li>
    </ul>
</template>
