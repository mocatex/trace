import { api } from "./client";
import { send } from "./errors";
import type { ExamSettings } from "./exams";

/** What every new exam starts with (Settings → Defaults for new exams). */
export function fetchExamDefaults(): Promise<ExamSettings> {
    return send(api.GET("/api/settings/exam-defaults"));
}

/** Only new exams use them; existing exams keep their settings. */
export function saveExamDefaults(defaults: ExamSettings): Promise<ExamSettings> {
    return send(api.PUT("/api/settings/exam-defaults", { body: defaults }));
}
