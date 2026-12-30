<script setup lang="ts">
/** Archive (or unarchive) and delete, for the selected rows of a list with an archive. */
import { useI18n } from "vue-i18n";

defineProps<{
    n: number;
    archived: boolean;
    /** Read-only rows are among them. */
    disabled?: boolean;
}>();
const emit = defineEmits<{ archive: []; delete: [] }>();

const { t } = useI18n();
</script>

<template>
    <div v-if="n > 0" class="flex flex-wrap gap-2">
        <UButton
            :icon="archived ? 'i-lucide-archive-restore' : 'i-lucide-archive'"
            color="neutral"
            variant="outline"
            :label="t(archived ? 'common.unarchiveN' : 'common.archiveN', { n })"
            :disabled="disabled"
            data-archive-selected
            @click="emit('archive')"
        />
        <UButton
            icon="i-lucide-trash-2"
            color="error"
            variant="outline"
            :label="t('common.deleteN', { n })"
            :disabled="disabled"
            data-delete-selected
            @click="emit('delete')"
        />
    </div>
</template>
