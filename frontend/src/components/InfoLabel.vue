<script setup lang="ts">
/** A form field's label with an (i) beside it: `<template #label><InfoLabel … /></template>`
 *  in a UFormField. Its required mark (*) stays. */
import InfoTip from "@/components/InfoTip.vue";

defineProps<{ label: string; info: string }>();
</script>

<template>
    <span class="inline-flex items-center gap-1.5">{{ label }}<InfoTip :text="info" /></span>
</template>
