<script setup lang="ts">
/** Who writes the exam later, a line per version: what it still needs, and what to do next. */
import { useI18n } from "vue-i18n";

import type { Exam } from "@/api/exams";
import type { LateExams, LateGroup } from "@/composables/useLateExams";
import { preparationIssues } from "@/examState";
import { studentName } from "@/matching";
import { paths } from "@/router/paths";

const props = defineProps<{ exam: Exam; late: LateExams }>();
const { t } = useI18n();

function version({ form }: LateGroup): string {
    return form.kind === "variant"
        ? t("exams.variant", { label: form.label ?? "" })
        : t("lateExams.sameVersion");
}

/** For a variant in preparation: what grading still needs from it. */
function open({ form }: LateGroup): string {
    return form.in_preparation
        ? preparationIssues(props.exam, form)
              .map((issue) => t(issue.key, issue.n))
              .join(" · ")
        : "";
}
</script>

<template>
    <ul v-if="late.groups.value.length > 0" class="flex flex-col gap-2" data-late-plans>
        <li
            v-for="group in late.groups.value"
            :key="group.form.id"
            class="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg px-3 py-2 text-sm ring-1 ring-default"
            :data-late-form="group.form.id"
        >
            <UIcon name="i-lucide-calendar-clock" class="size-4 shrink-0 text-muted" />
            <span class="min-w-0 flex-1">
                <span class="font-medium text-highlighted">{{
                    t("lateExams.writesLater", {
                        names: group.students.map(studentName).join(", "),
                    })
                }}</span>
                <span class="text-muted"> · {{ version(group) }}</span>
                <span v-if="open(group)" class="text-warning"> · {{ open(group) }}</span>
            </span>
            <UButton
                v-if="group.form.in_preparation"
                icon="i-lucide-list-checks"
                color="neutral"
                variant="outline"
                size="sm"
                :label="t('lateExams.editVariant')"
                :to="paths.variant(exam.id, group.form.id)"
            />
            <UButton
                icon="i-lucide-upload"
                color="neutral"
                variant="outline"
                size="sm"
                :label="t('lateExams.uploadScan')"
                data-late-scan
                @click="late.upload(group.form)"
            />
            <UTooltip :text="t('lateExams.cancel')">
                <UButton
                    icon="i-lucide-x"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    :aria-label="t('lateExams.cancel')"
                    data-late-cancel
                    @click="late.cancel(group)"
                />
            </UTooltip>
        </li>
    </ul>
</template>
