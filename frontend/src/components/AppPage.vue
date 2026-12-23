<script setup lang="ts">
/**
 * The frame of every page: a rounded card on the grey window background, with the emerald
 * glow at the top. Its content scrolls inside the card, without a scrollbar, and stays at
 * most 80rem wide.
 */
const PANEL_UI = {
    root: "my-2 me-2 min-h-0 overflow-hidden rounded-2xl border border-default bg-default shadow-xs trace-glow",
    body: "scrollbar-none p-6 lg:px-10 lg:py-8",
} as const;
</script>

<template>
    <UDashboardPanel :ui="PANEL_UI">
        <template #body>
            <div class="mx-auto flex w-full max-w-7xl flex-col gap-6">
                <slot />
            </div>
        </template>
    </UDashboardPanel>
</template>
