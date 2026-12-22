<script setup lang="ts">
/**
 * A course as a big card (class page): the module, its name and the term. A click anywhere
 * opens the course; the ⋮ button and right-click show `actions` (none: no menu).
 */
import type { DropdownMenuItem } from "@nuxt/ui";
import { useI18n } from "vue-i18n";

import type { Course } from "@/api/courses";
import KindIcon from "@/components/KindIcon.vue";
import { paths } from "@/router/paths";

defineProps<{ course: Course; actions: DropdownMenuItem[][] }>();

const { t } = useI18n();
</script>

<template>
    <UContextMenu :items="actions" :disabled="actions.length === 0">
        <article
            class="group relative flex items-start gap-4 rounded-xl border border-default bg-default p-4 transition hover:border-accented hover:shadow-sm"
        >
            <KindIcon kind="course" />
            <div class="flex min-w-0 flex-1 flex-col gap-0.5">
                <div class="flex items-center gap-2">
                    <!-- The link covers the whole card (after:inset-0); the ⋮ button sits above it. -->
                    <RouterLink
                        :to="paths.course(course.id)"
                        class="text-lg font-semibold text-highlighted after:absolute after:inset-0 after:rounded-xl focus-visible:outline-none focus-visible:after:outline-2 focus-visible:after:outline-primary"
                    >
                        {{ course.module.code }}
                    </RouterLink>
                    <UBadge :label="course.term" color="neutral" variant="subtle" />
                    <UBadge
                        v-if="course.module.archived_at"
                        :label="t('common.archivedBadge')"
                        color="neutral"
                        variant="subtle"
                        size="sm"
                    />
                    <UDropdownMenu v-if="actions.length > 0" :items="actions">
                        <UButton
                            icon="i-lucide-ellipsis-vertical"
                            color="neutral"
                            variant="ghost"
                            size="sm"
                            class="relative z-10 -me-2 ms-auto"
                            :aria-label="t('common.actions')"
                        />
                    </UDropdownMenu>
                </div>
                <!-- Always one line, with or without a module name: all cards are equally high. -->
                <div class="flex min-h-6 items-center justify-between gap-3">
                    <span class="truncate text-muted" :title="course.module.name ?? undefined">
                        {{ course.module.name }}
                    </span>
                    <span
                        class="ms-auto flex shrink-0 items-center gap-1 text-sm text-muted transition-colors group-hover:text-highlighted"
                    >
                        {{ t("courses.open") }}
                        <UIcon
                            name="i-lucide-arrow-right"
                            class="size-4 transition-transform group-hover:translate-x-0.5"
                        />
                    </span>
                </div>
            </div>
        </article>
    </UContextMenu>
</template>
