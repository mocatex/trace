/**
 * How a background job's state looks and reads, shared by its progress card (`JobProgress`)
 * and the sidebar's run indicator (`RunIndicator`).
 */
import type { BadgeProps } from "@nuxt/ui";
import { useI18n } from "vue-i18n";

import type { Job, JobStatus } from "@/api/jobs";
import { useFormat } from "@/composables/useFormat";

export interface JobLook {
    icon: string;
    /** The bar's color. */
    color: NonNullable<BadgeProps["color"]>;
    /** The icon's color, written out so Tailwind finds the class. */
    text: string;
    spin?: boolean;
}

export const JOB_LOOK: Record<JobStatus, JobLook> = {
    scheduled: { icon: "i-lucide-calendar-clock", color: "neutral", text: "text-muted" },
    queued: { icon: "i-lucide-hourglass", color: "neutral", text: "text-muted" },
    running: { icon: "i-lucide-loader-circle", color: "primary", text: "text-primary", spin: true },
    pausing: { icon: "i-lucide-loader-circle", color: "warning", text: "text-warning", spin: true },
    paused: { icon: "i-lucide-circle-pause", color: "warning", text: "text-warning" },
    cancelling: {
        icon: "i-lucide-loader-circle",
        color: "neutral",
        text: "text-muted",
        spin: true,
    },
    done: { icon: "i-lucide-circle-check", color: "success", text: "text-success" },
    failed: { icon: "i-lucide-circle-x", color: "error", text: "text-error" },
    cancelled: { icon: "i-lucide-ban", color: "neutral", text: "text-muted" },
};

/** 0–100; null (a moving bar) only while it runs and the number of steps isn't known yet. */
export function jobPercent(job: Job | undefined): number | null {
    if (job?.total) {
        return Math.round((job.done / job.total) * 100);
    }
    if (job?.status === "done") {
        return 100;
    }
    return job?.status === "running" ? null : 0; // waiting: an empty bar, not a busy one
}

export interface JobState {
    /** "14:30" (today) or "13.01.2027 02:00"; "" if there's no such time. */
    time: (timestamp: string | null) => string;
    /** In full: "Paused: usage limit reached; continues at 14:30". */
    line: (job: Job) => string;
    /** For narrow places like the sidebar: "Paused until 14:30". */
    short: (job: Job) => string;
}

export function useJobState(): JobState {
    const { t } = useI18n();
    const format = useFormat();

    function time(timestamp: string | null): string {
        return timestamp ? format.moment(timestamp) : "";
    }

    function line(job: Job): string {
        let text: string;
        if (job.status === "paused" && job.pause_reason === "end_time") {
            text = t("jobs.state.pausedEndTime");
        } else if (job.status === "paused" && job.pause_reason === "usage_limit") {
            text = t("jobs.state.pausedUsageLimit", { time: time(job.resume_after) });
        } else if (job.status === "paused" && job.pause_reason === "missed_window") {
            text = t("jobs.state.pausedMissedWindow");
        } else {
            text = t(`jobs.state.${job.status}`, { time: time(job.start_at) });
        }
        const waiting: boolean = ["scheduled", "queued", "running"].includes(job.status);
        return job.end_at && waiting
            ? `${text} · ${t("jobs.endsAt", { time: time(job.end_at) })}`
            : text;
    }

    function short(job: Job): string {
        if (job.status === "pausing" || job.status === "cancelling") {
            return t(`jobs.short.${job.status}`);
        }
        if (job.status === "paused" && job.pause_reason === "usage_limit") {
            return t("jobs.short.pausedUntil", { time: time(job.resume_after) });
        }
        if (job.status === "paused" && job.pause_reason === "end_time") {
            return t("jobs.short.pausedEndTime");
        }
        if (job.status === "paused" && job.pause_reason === "missed_window") {
            return t("jobs.short.pausedMissedWindow");
        }
        return t(`jobs.state.${job.status}`, { time: time(job.start_at) });
    }

    return { time, line, short };
}
