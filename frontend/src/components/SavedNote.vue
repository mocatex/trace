<script setup lang="ts">
/** "Saved", under a setting's explanation, after a change was stored. */
import { useI18n } from "vue-i18n";

const { t } = useI18n();
</script>

<template>
    <p class="flex items-center gap-1 text-sm text-success" data-saved>
        <UIcon name="i-lucide-check" class="size-4" />
        {{ t("settings.savedNote") }}
    </p>
</template>
