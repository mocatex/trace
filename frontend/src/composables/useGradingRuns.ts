/**
 * The recent grading runs of every exam, shared by the sidebar's run indicator, the browser
 * tab's title and the Grading step. Only the indicator asks the backend (`poll`): every 2 s
 * while a run is unfinished, every 10 s otherwise. A run that has ended stays until the teacher
 * has looked: opened its exam's Grading step (`seeExam`) or put it away with × (`dismiss`).
 * Which ones they've looked at is kept in this browser.
 */
import { createSharedComposable, StorageSerializers, useLocalStorage } from "@vueuse/core";
import { computed, ref, type ComputedRef, type Ref } from "vue";

import { fetchRecentRuns, type RecentRun } from "@/api/grading";
import { FINISHED } from "@/api/jobs";

/** How often the runs are asked for while one is unfinished, and otherwise. */
export const BUSY_MS = 2000;
export const IDLE_MS = 10_000;

export interface GradingRuns {
    /** As last fetched, newest first. */
    runs: Ref<RecentRun[]>;
    /** Unfinished ones, and those ended that the teacher hasn't looked at yet. */
    shown: ComputedRef<RecentRun[]>;
    /** Asks the backend now and keeps asking until the returned function is called. */
    poll: () => () => void;
    /** Asks now, if anything is polling (e.g. right after a run was started). */
    refresh: () => void;
    dismiss: (jobId: number) => void;
    /** The teacher is on this exam's Grading step: its runs that have ended are looked at. */
    seeExam: (examId: number) => void;
}

export function ended(run: RecentRun): boolean {
    return FINISHED.includes(run.job.status);
}

function create(): GradingRuns {
    const runs = ref<RecentRun[]>([]);
    /** Ended runs looked at. null until the first answer: then every run that has already
     * ended counts as looked at, so a new browser doesn't bring up last week's runs. */
    const seen = useLocalStorage<number[] | null>("trace-seen-runs", null, {
        serializer: StorageSerializers.object,
    });
    const shown = computed<RecentRun[]>(() =>
        runs.value.filter((run) => !ended(run) || !(seen.value ?? []).includes(run.job.id)),
    );
    let pollers = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    /** The newest request: an older answer still on its way is dropped. */
    let latest = 0;

    function remember(next: RecentRun[]): void {
        const endedIds: number[] = next.filter(ended).map((run) => run.job.id);
        if (seen.value === null) {
            seen.value = endedIds;
            return;
        }
        // Forget runs no longer listed (ended more than a week ago, or their exam deleted).
        const kept: number[] = seen.value.filter((id) => endedIds.includes(id));
        if (kept.length !== seen.value.length) {
            seen.value = kept;
        }
    }

    async function ask(): Promise<void> {
        clearTimeout(timer);
        const mine: number = ++latest;
        try {
            const next: RecentRun[] = await fetchRecentRuns();
            if (mine !== latest) {
                return;
            }
            runs.value = next;
            remember(next);
        } catch {
            // Backend briefly unreachable (e.g. restarting): keep trying.
        }
        if (mine === latest && pollers > 0) {
            const busy: boolean = runs.value.some((run) => !ended(run));
            timer = setTimeout(() => void ask(), busy ? BUSY_MS : IDLE_MS);
        }
    }

    function poll(): () => void {
        pollers += 1;
        if (pollers === 1) {
            void ask();
        }
        return () => {
            pollers -= 1;
            if (pollers === 0) {
                clearTimeout(timer);
                latest += 1; // an answer still on its way doesn't start polling again
            }
        };
    }

    function refresh(): void {
        if (pollers > 0) {
            void ask();
        }
    }

    function look(ids: number[]): void {
        const known: number[] = seen.value ?? [];
        const fresh: number[] = ids.filter((id) => !known.includes(id));
        if (fresh.length > 0) {
            seen.value = [...known, ...fresh];
        }
    }

    return {
        runs,
        shown,
        poll,
        refresh,
        dismiss: (jobId) => {
            look([jobId]);
        },
        seeExam: (examId) => {
            look(
                runs.value
                    .filter((run) => run.exam.id === examId && ended(run))
                    .map((run) => run.job.id),
            );
        },
    };
}

/** One shared state while any component uses it. */
export const useGradingRuns: () => GradingRuns = createSharedComposable(create);
