<script setup lang="ts">
/**
 * A course as a big card (class page): the module, its name and the term. A click anywhere
 * opens the course; the ⋮ button and right-click show `actions` (none: no menu).
 */
import type { DropdownMenuItem } from "@nuxt/ui";
import { useI18n } from "vue-i18n";

import type { Course } from "@/api/courses";
import KindIcon from "@/components/KindIcon.vue";

defineProps<{ course: Course; actions: DropdownMenuItem[][] }>();

const { t } = useI18n();
</script>

<template>
    <UContextMenu :items="actions" :disabled="actions.length === 0">
        <article
            class="group relative flex min-h-36 flex-col gap-5 rounded-xl border border-default bg-default p-5 transition hover:border-accented hover:shadow-sm"
        >
            <div class="flex items-start gap-4">
                <KindIcon kind="course" />
                <div class="flex min-w-0 flex-1 flex-col gap-0.5">
                    <span class="flex items-center gap-2">
                        <!-- The link covers the whole card (after:inset-0); the ⋮ button sits above it. -->
                        <RouterLink
                            :to="`/courses/${String(course.id)}`"
                            class="text-lg font-semibold text-highlighted after:absolute after:inset-0 after:rounded-xl focus-visible:outline-none focus-visible:after:outline-2 focus-visible:after:outline-primary"
                        >
                            {{ course.module.code }}
                        </RouterLink>
                        <UBadge
                            v-if="course.module.archived_at"
                            :label="t('common.archivedBadge')"
                            color="neutral"
                            variant="subtle"
                            size="sm"
                        />
                    </span>
                    <span class="line-clamp-2 text-muted">{{ course.module.name }}</span>
                </div>
                <UDropdownMenu v-if="actions.length > 0" :items="actions">
                    <UButton
                        icon="i-lucide-ellipsis-vertical"
                        color="neutral"
                        variant="ghost"
                        class="relative z-10 -me-2 -mt-1"
                        :aria-label="t('common.actions')"
                    />
                </UDropdownMenu>
            </div>
            <div class="mt-auto flex items-center justify-between gap-3">
                <UBadge :label="course.term" color="neutral" variant="subtle" />
                <span
                    class="flex items-center gap-1 text-sm text-muted transition-colors group-hover:text-highlighted"
                >
                    {{ t("courses.open") }}
                    <UIcon
                        name="i-lucide-arrow-right"
                        class="size-4 transition-transform group-hover:translate-x-0.5"
                    />
                </span>
            </div>
        </article>
    </UContextMenu>
</template>
