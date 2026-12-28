<script setup lang="ts">
/** A part of an answer's result that is folded at first: one line that opens on click. */
import { ref } from "vue";

defineProps<{ icon: string }>();
defineSlots<{ title: () => unknown; default: () => unknown }>();

const open = ref<boolean>(false);
</script>

<template>
    <section class="rounded-lg ring-1 ring-default">
        <UCollapsible v-model:open="open">
            <button
                type="button"
                class="flex w-full items-center gap-2 p-3 text-start text-sm font-medium text-highlighted"
                data-toggle
            >
                <UIcon :name="icon" class="size-4 text-muted" />
                <slot name="title" />
                <UIcon
                    name="i-lucide-chevron-down"
                    class="ms-auto size-4 text-muted transition"
                    :class="{ 'rotate-180': open }"
                />
            </button>
            <template #content>
                <div class="border-t border-default p-3"><slot /></div>
            </template>
        </UCollapsible>
    </section>
</template>
