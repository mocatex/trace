<script setup lang="ts">
/** A part of an answer's result that is folded at first: one line that opens on click. */
import { ref } from "vue";

defineProps<{
    icon: string;
    /** A small grey line without a box: for what is rarely needed. */
    quiet?: boolean;
}>();
defineSlots<{ title: () => unknown; default: () => unknown }>();

const open = ref<boolean>(false);
</script>

<template>
    <section :class="{ 'rounded-lg ring-1 ring-default': !quiet }">
        <UCollapsible v-model:open="open">
            <button
                type="button"
                class="flex items-center gap-2 text-start"
                :class="
                    quiet
                        ? 'text-xs text-muted hover:text-highlighted'
                        : 'w-full p-3 text-sm font-medium text-highlighted'
                "
                data-toggle
            >
                <UIcon :name="icon" class="size-4 text-muted" />
                <slot name="title" />
                <UIcon
                    name="i-lucide-chevron-down"
                    class="size-4 text-muted transition"
                    :class="{ 'rotate-180': open, 'ms-auto': !quiet }"
                />
            </button>
            <template #content>
                <div :class="quiet ? 'pt-3' : 'border-t border-default p-3'"><slot /></div>
            </template>
        </UCollapsible>
    </section>
</template>
