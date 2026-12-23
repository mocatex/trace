<script setup lang="ts">
/**
 * One sidebar entry. Grey by default; the active one shows its icon and label in its kind's
 * color on a soft tint of it. A section stays active on its detail pages too (Classes on
 * /classes/3), and on the pages of its parts (`also`: Exams on /exercises/5).
 */
import { computed } from "vue";
import { useRoute } from "vue-router";

import { KINDS, type Kind } from "@/kinds";

const props = defineProps<{ kind: Kind; to: string; label: string; also?: string[] }>();

const route = useRoute();
const active = computed<boolean>(() =>
    [props.to, ...(props.also ?? [])].some(
        (path) => route.path === path || route.path.startsWith(`${path}/`),
    ),
);
</script>

<template>
    <RouterLink
        :to="to"
        :aria-current="active ? 'page' : undefined"
        :class="[
            'group flex items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-primary',
            active ? KINDS[kind].nav : 'text-muted hover:bg-neutral-500/10 hover:text-highlighted',
        ]"
    >
        <UIcon
            :name="KINDS[kind].icon"
            :class="['size-5 shrink-0', active ? '' : 'text-dimmed group-hover:text-muted']"
        />
        {{ label }}
    </RouterLink>
</template>
