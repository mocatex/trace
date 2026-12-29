import { useToast } from "@nuxt/ui/composables";
import {
    computed,
    onBeforeUnmount,
    ref,
    toValue,
    watch,
    type ComputedRef,
    type MaybeRefOrGetter,
    type Ref,
} from "vue";

import {
    cancelJob,
    FINISHED,
    fetchJob,
    pauseJob,
    resumeJob,
    scheduleJob,
    type Job,
} from "@/api/jobs";
import { errorMessage } from "@/i18n";

/** How often a job's progress is asked for while it's shown (build plan §3.7). */
export const POLL_MS = 1000;

export interface JobHandle {
    /** The job as last fetched; undefined until the first answer. */
    job: Ref<Job | undefined>;
    /** Done, failed or cancelled: it won't change any more. */
    finished: ComputedRef<boolean>;
    pause: () => Promise<void>;
    resume: () => Promise<void>;
    /** Waiting or paused: a new start (null: now) and end time (null: until it's done). */
    schedule: (startAt: string | null, endAt: string | null) => Promise<void>;
    cancel: () => Promise<void>;
}

/**
 * A job's state, fetched every second until it's finished (also while paused or scheduled:
 * it may continue by itself). Pause, resume and cancel show the new state at once; a refused
 * one (e.g. the job just ended) says why in a toast. `onFinished` runs once when it ends;
 * `unfinished`: the page knows it wasn't yet, so also if it has by the first answer.
 */
export function useJob(
    id: MaybeRefOrGetter<number | undefined>,
    onFinished?: (job: Job) => void,
    unfinished = false,
): JobHandle {
    const toast = useToast();
    const job = ref<Job>();
    const finished = computed<boolean>(
        () => job.value !== undefined && FINISHED.includes(job.value.status),
    );
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    /** The newest request: an older one still on its way (e.g. when Pause was clicked
     * meanwhile) neither shows its outdated answer nor keeps a second round of polling going. */
    let latest = 0;

    function show(next: Job): void {
        const wasRunning: boolean = job.value ? !FINISHED.includes(job.value.status) : unfinished;
        job.value = next;
        if (wasRunning && FINISHED.includes(next.status)) {
            onFinished?.(next);
        }
    }

    async function poll(): Promise<void> {
        clearTimeout(timer);
        const mine: number = ++latest;
        const current: number | undefined = toValue(id);
        if (current === undefined) {
            return;
        }
        try {
            const next: Job = await fetchJob(current);
            if (mine === latest && current === toValue(id)) {
                show(next);
            }
        } catch {
            // Backend briefly unreachable (e.g. restarting): keep trying.
        }
        if (mine === latest && !stopped && !finished.value) {
            // Again in a second; not after the page is left, nor once the job has ended.
            timer = setTimeout(() => void poll(), POLL_MS);
        }
    }

    watch(
        () => toValue(id),
        () => {
            job.value = undefined;
            void poll();
        },
        { immediate: true },
    );

    onBeforeUnmount(() => {
        stopped = true;
        clearTimeout(timer);
    });

    async function act(request: (id: number) => Promise<Job>): Promise<void> {
        const current: number | undefined = toValue(id);
        if (current === undefined) {
            return;
        }
        try {
            const next: Job = await request(current);
            latest += 1; // what the backend said before this change is outdated now
            show(next);
        } catch (error: unknown) {
            toast.add({
                title: errorMessage(error),
                color: "error",
                icon: "i-lucide-circle-alert",
            });
        }
        void poll(); // also restarts polling after a resume
    }

    return {
        job,
        finished,
        pause: () => act(pauseJob),
        resume: () => act(resumeJob),
        schedule: (startAt, endAt) => act((current) => scheduleJob(current, startAt, endAt)),
        cancel: () => act(cancelJob),
    };
}
