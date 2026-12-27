<script setup lang="ts">
/** One setting in Settings: its title and a short explanation on the left, the controls on the
 * right; below each other while the card is narrower than 48rem (its own width, not the
 * window's: the sidebar takes part of the window). `aside` goes under the explanation, e.g. a
 * "Saved" note. */
defineProps<{ title: string; hint?: string; icon?: string }>();
</script>

<template>
    <section class="@container">
        <div class="grid gap-4 p-6 @3xl:grid-cols-[minmax(0,20rem)_1fr]">
            <div class="flex flex-col gap-2">
                <h2 class="flex items-center gap-2 font-semibold text-highlighted">
                    <UIcon v-if="icon" :name="icon" class="size-4 text-muted" />
                    {{ title }}
                </h2>
                <p v-if="hint" class="text-sm text-muted">{{ hint }}</p>
                <slot name="aside" />
            </div>
            <div class="flex max-w-xl min-w-0 flex-col gap-5">
                <slot />
            </div>
        </div>
    </section>
</template>
