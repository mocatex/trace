<script setup lang="ts">
/**
 * The exam's student reports: the teacher's own texts in them (saved while typing) and a line
 * per student, which opens the report as it would be now. Always with names: a report is
 * for its student.
 */
import { useDebounceFn } from "@vueuse/core";
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import type { Exam } from "@/api/exams";
import {
    fetchReports,
    setReportTexts,
    type ReportCopy,
    type Reports,
    type ReportTexts,
} from "@/api/reports";
import ReportPreview from "@/components/ReportPreview.vue";
import SavedNote from "@/components/SavedNote.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import { useFormat } from "@/composables/useFormat";
import { useResource } from "@/composables/useResource";
import { errorMessage } from "@/i18n";
import { MARK_TEXT, markColor } from "@/markColors";

const props = defineProps<{ exam: Exam }>();

const { t, locale } = useI18n();
const format = useFormat();

const reports = useResource<Reports>(() => fetchReports(props.exam.id));
const several = computed<boolean>(
    () => reports.data.value?.copies.some((copy) => copy.variant !== null) ?? false,
);

function nameOf(copy: ReportCopy): string {
    return copy.student
        ? `${copy.student.last_name} ${copy.student.first_name}`
        : t("regions.copy", { n: copy.copy_number });
}

const copies = computed<ReportCopy[]>(() =>
    (reports.data.value?.copies ?? []).toSorted((a, b) =>
        nameOf(a).localeCompare(nameOf(b), locale.value),
    ),
);

type Field = keyof ReportTexts;
const FIELDS: readonly { key: Field; max: number }[] = [
    { key: "message", max: 2000 },
    { key: "hand_in", max: 500 },
];
const texts = ref<ReportTexts>({ message: "", hand_in: "" });
/** What TRACE has stored; undefined until it was loaded. */
const stored = ref<ReportTexts>();
/** The field typed in last: the one that says "Saved". */
const edited = ref<Field>();
const saved = ref<boolean>(false);
const error = ref<string>();

watch(reports.data, (loaded) => {
    if (loaded && !stored.value) {
        stored.value = textsOf(loaded);
        texts.value = textsOf(loaded);
    }
});

function textsOf({ message, hand_in }: ReportTexts): ReportTexts {
    return { message, hand_in };
}

async function save(): Promise<void> {
    const now: ReportTexts = {
        message: texts.value.message.trim(),
        hand_in: texts.value.hand_in.trim(),
    };
    const before: ReportTexts | undefined = stored.value;
    if (!before || (now.message === before.message && now.hand_in === before.hand_in)) {
        return;
    }
    try {
        stored.value = textsOf(await setReportTexts(props.exam.id, now));
        saved.value = true;
        error.value = undefined;
    } catch (caught: unknown) {
        saved.value = false;
        error.value = errorMessage(caught);
    }
}

const saveSoon = useDebounceFn(save, 600);
function typed(field: Field): void {
    edited.value = field;
    saved.value = false;
    void saveSoon();
}
/** Left empty, the hand-in text is the default again: show it. */
async function left(): Promise<void> {
    await save();
    if (texts.value.hand_in.trim() === "" && stored.value) {
        texts.value.hand_in = stored.value.hand_in;
    }
}
onBeforeUnmount(() => void save());

const shown = ref<number>();
const items = computed(() => copies.value.map((c) => ({ copyId: c.copy_id, name: nameOf(c) })));

/** With the texts as they are typed, not as it was a moment ago. */
async function open(copyId: number): Promise<void> {
    await save();
    shown.value = copyId;
}
</script>

<template>
    <div class="flex flex-col gap-8">
        <UAlert
            v-if="reports.error.value"
            color="error"
            variant="subtle"
            icon="i-lucide-circle-alert"
            :title="errorMessage(reports.error.value)"
        />
        <USkeleton v-else-if="!reports.data.value" class="h-64 w-full" />
        <template v-else>
            <div class="flex flex-col gap-3">
                <div class="grid gap-6 lg:grid-cols-2">
                    <section v-for="field in FIELDS" :key="field.key" class="flex flex-col gap-3">
                        <div class="flex items-center justify-between gap-3">
                            <SectionTitle :info="t(`reports.${field.key}Info`)">{{
                                t(`reports.${field.key}`)
                            }}</SectionTitle>
                            <SavedNote v-if="saved && edited === field.key" />
                        </div>
                        <UTextarea
                            v-model="texts[field.key]"
                            :rows="2"
                            autoresize
                            :maxlength="field.max"
                            :placeholder="t(`reports.${field.key}Placeholder`)"
                            :aria-label="t(`reports.${field.key}`)"
                            class="w-full"
                            :data-text="field.key"
                            @update:model-value="typed(field.key)"
                            @blur="left"
                        />
                    </section>
                </div>
                <UAlert v-if="error" color="error" variant="subtle" :title="error" />
            </div>

            <section class="flex flex-col gap-3">
                <SectionTitle :count="copies.length" :info="t('reports.listInfo')">{{
                    t("reports.list")
                }}</SectionTitle>
                <div class="overflow-x-auto rounded-lg ring-1 ring-default">
                    <table class="w-full border-separate border-spacing-0 text-sm tabular-nums">
                        <thead>
                            <tr
                                class="*:border-b *:border-default *:bg-elevated *:px-3 *:py-2 *:font-medium"
                            >
                                <th class="text-start text-muted">
                                    {{ t("reviewTable.student") }}
                                </th>
                                <th v-if="several" class="text-start text-muted">
                                    {{ t("reports.variant") }}
                                </th>
                                <th class="text-end text-highlighted">
                                    {{ t("reviewTable.total") }}
                                </th>
                                <th class="text-end text-highlighted">
                                    {{ t("reviewTable.mark") }}
                                </th>
                                <th>
                                    <span class="sr-only">{{ t("reports.preview") }}</span>
                                </th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr
                                v-for="(copy, index) in copies"
                                :key="copy.copy_id"
                                class="*:border-default *:px-3 *:py-2"
                                :class="{ '*:border-b': index < copies.length - 1 }"
                                :data-report="copy.copy_id"
                            >
                                <th class="text-start font-medium text-highlighted">
                                    {{ nameOf(copy) }}
                                </th>
                                <td v-if="several" class="text-muted">{{ copy.variant }}</td>
                                <td class="text-end whitespace-nowrap text-highlighted">
                                    <span v-if="copy.missing > 0" class="me-2 text-xs text-muted">{{
                                        t("reviewTable.missing", { n: copy.missing }, copy.missing)
                                    }}</span
                                    >{{ format.points(copy.points) }}
                                    <span class="text-muted"
                                        >/ {{ format.points(copy.max_points) }}</span
                                    >
                                </td>
                                <td class="text-end font-semibold text-highlighted">
                                    <span
                                        v-if="copy.mark !== null"
                                        class="inline-block min-w-13 rounded-md px-2 py-0.5 text-center"
                                        :style="{
                                            backgroundColor: markColor(copy.mark),
                                            color: MARK_TEXT,
                                        }"
                                        >{{ copy.mark.toFixed(2) }}</span
                                    >
                                    <template v-else>–</template>
                                </td>
                                <td class="text-end">
                                    <UButton
                                        icon="i-lucide-eye"
                                        color="neutral"
                                        variant="ghost"
                                        size="sm"
                                        :label="t('reports.preview')"
                                        :aria-label="t('reports.previewOf', { name: nameOf(copy) })"
                                        :data-preview="copy.copy_id"
                                        @click="open(copy.copy_id)"
                                    />
                                </td>
                            </tr>
                        </tbody>
                    </table>
                </div>
            </section>
            <ReportPreview v-model="shown" :reports="items" />
        </template>
    </div>
</template>
