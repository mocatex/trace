/**
 * What an exercise's re-grade from the review (spec §4.6) changed: once it has ended, the review
 * is loaded again and a toast says how many answers have more or fewer points than before it.
 */
import { useToast } from "@nuxt/ui/composables";
import { watch, type Ref } from "vue";
import { useI18n } from "vue-i18n";

import type { Job } from "@/api/jobs";
import type { Review } from "@/api/review";

/** Points by sheet; null: none (blank, or to grade by hand). */
type Points = Map<number, number | null>;

export function useExerciseRegrades(
    review: Ref<Review | undefined>,
    reload: () => Promise<void>,
): { finished: (exerciseId: number, job: Job) => Promise<void> } {
    const { t } = useI18n();
    const toast = useToast();

    const exerciseOf = (id: number): Review["exercises"][number] | undefined =>
        review.value?.exercises.find((e) => e.exercise_id === id);
    const pointsOf = (id: number): Points =>
        new Map(exerciseOf(id)?.answers.map((a) => [a.sheet_id, a.points]));

    /** By job, from before its first answer: the review is loaded again after every decision, so
     * later it holds new points already. Nothing for one that had begun when the page opened. */
    const before = new Map<number, Points>();
    watch(
        () => review.value?.regrades,
        (regrades) => {
            for (const { exercise_id: id, job } of regrades ?? []) {
                if (job.done === 0 && !before.has(job.id)) {
                    before.set(job.id, pointsOf(id));
                }
            }
        },
        { immediate: true },
    );

    async function finished(exerciseId: number, job: Job): Promise<void> {
        const old: Points | undefined = before.get(job.id);
        await reload();
        if (job.status !== "done") {
            return; // failed or stopped: the page says what's still to do
        }
        const changes: number[] = [...pointsOf(exerciseId)].map(([sheet, now]) => {
            const then: number | null = old?.get(sheet) ?? null;
            return now === null || then === null ? 0 : now - then;
        });
        const more: number = changes.filter((c) => c > 0).length;
        const fewer: number = changes.filter((c) => c < 0).length;
        const changed: string =
            more + fewer === 0
                ? t("observationActions.regradedSame")
                : t("observationActions.regradedChanges", { more, fewer });
        toast.add({
            title: t("observationActions.regraded", {
                label: exerciseOf(exerciseId)?.label ?? "",
            }),
            description: old && changed,
            color: "success",
            icon: "i-lucide-check",
        });
    }

    return { finished };
}
