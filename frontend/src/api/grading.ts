import type { Schedule } from "@/schedule";

import { api } from "./client";
import { send } from "./errors";
import type { components } from "./schema";

/** How many of the exam's answers have which result, and its latest grading run. */
export type Grading = components["schemas"]["GradingOut"];

export function fetchGrading(examId: number): Promise<Grading> {
    return send(api.GET("/api/exams/{exam_id}/grading", { params: { path: { exam_id: examId } } }));
}

/** A run that grades every answer without a current result: now, or at a set time (and
 * pausing by itself at an end time). 409 `grading_running`, `exam_not_grading`,
 * `grader_unavailable`, `job_end_before_start`. */
export function startGrading(examId: number, schedule?: Schedule): Promise<Grading> {
    return send(
        api.POST("/api/exams/{exam_id}/grading/run", {
            params: { path: { exam_id: examId } },
            body: schedule ?? {},
        }),
    );
}

/** Per exercise: how its answers were graded, and their average points. */
export type ExerciseResult = components["schemas"]["ExerciseResultOut"];
/** One exercise's answers with their latest results. */
export type ExerciseAnswers = components["schemas"]["ExerciseAnswersOut"];
export type AnswerResult = components["schemas"]["AnswerResultOut"];
export type AnswerState = AnswerResult["state"];
/** One answer in full: its grade (points per criterion, feedback, flags) and the AI calls. */
export type AnswerDetail = components["schemas"]["AnswerDetailOut"];
export type AnswerCall = AnswerDetail["calls"][number];
export type CriterionPoints = components["schemas"]["CriterionResultOut"];

export function fetchResults(examId: number): Promise<ExerciseResult[]> {
    return send(
        api.GET("/api/exams/{exam_id}/grading/results", { params: { path: { exam_id: examId } } }),
    );
}

export function fetchExerciseAnswers(exerciseId: number): Promise<ExerciseAnswers> {
    return send(
        api.GET("/api/exercises/{exercise_id}/results", {
            params: { path: { exercise_id: exerciseId } },
        }),
    );
}

export function fetchAnswerDetail(sheetId: number): Promise<AnswerDetail> {
    return send(
        api.GET("/api/answer-sheets/{sheet_id}/result", {
            params: { path: { sheet_id: sheetId } },
        }),
    );
}

/** Sets or (with an empty note) removes the teacher's note on an answer; it goes into every
 * grading of the answer until removed, so its grade is out of date now. 409
 * `note_names_student`, `answer_blank`. */
export function saveNote(sheetId: number, note: string): Promise<AnswerDetail> {
    return send(
        api.PUT("/api/answer-sheets/{sheet_id}/note", {
            params: { path: { sheet_id: sheetId } },
            body: { note },
        }),
    );
}

/** Grades the answer again right away, with its note. 409 `regrade_running`. */
export function regradeAnswer(sheetId: number): Promise<AnswerDetail> {
    return send(
        api.POST("/api/answer-sheets/{sheet_id}/regrade", {
            params: { path: { sheet_id: sheetId } },
        }),
    );
}

/** A grading run with its exam: the sidebar's run indicator and the browser tab's title. */
export type RecentRun = components["schemas"]["RecentRunOut"];

/** Every unfinished grading run, and those done or failed in the last 7 days; newest first. */
export function fetchRecentRuns(): Promise<RecentRun[]> {
    return send(api.GET("/api/grading/runs"));
}
