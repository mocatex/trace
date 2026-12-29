import type { Component } from "vue";
import { createRouter, createWebHistory, type RouteRecordRaw } from "vue-router";

import { STEPS, type StepKey } from "@/examSteps";
import ClassesPage from "@/pages/ClassesPage.vue";
import ClassPage from "@/pages/ClassPage.vue";
import CoursePage from "@/pages/CoursePage.vue";
import CoursesPage from "@/pages/CoursesPage.vue";
import ContestedStep from "@/pages/exam/ContestedStep.vue";
import EvaluationStep from "@/pages/exam/EvaluationStep.vue";
import ExamLayout from "@/pages/exam/ExamLayout.vue";
import ExercisesStep from "@/pages/exam/ExercisesStep.vue";
import GradingStep from "@/pages/exam/GradingStep.vue";
import RegionsStep from "@/pages/exam/RegionsStep.vue";
import ReportsStep from "@/pages/exam/ReportsStep.vue";
import ReviewStep from "@/pages/exam/ReviewStep.vue";
import ScansStep from "@/pages/exam/ScansStep.vue";
import StudentsStep from "@/pages/exam/StudentsStep.vue";
import ExamsPage from "@/pages/ExamsPage.vue";
import ExercisePage from "@/pages/ExercisePage.vue";
import ModulePage from "@/pages/ModulePage.vue";
import ModulesPage from "@/pages/ModulesPage.vue";
import PlaceholderPage from "@/pages/PlaceholderPage.vue";
import AiTab from "@/pages/settings/AiTab.vue";
import DeveloperTab from "@/pages/settings/DeveloperTab.vue";
import ExamsTab from "@/pages/settings/ExamsTab.vue";
import GeneralTab from "@/pages/settings/GeneralTab.vue";
import SettingsPage from "@/pages/SettingsPage.vue";

declare module "vue-router" {
    interface RouteMeta {
        /** The exam step a page shows (under /exams/<id>/). */
        step?: StepKey;
    }
}

const STEP_PAGES: Record<StepKey, Component> = {
    exercises: ExercisesStep,
    scans: ScansStep,
    regions: RegionsStep,
    students: StudentsStep,
    grading: GradingStep,
    review: ReviewStep,
    reports: ReportsStep,
    contested: ContestedStep,
    evaluation: EvaluationStep,
};

/** One page per step. */
const examSteps: RouteRecordRaw[] = STEPS.map((step) => ({
    path: step.key,
    component: STEP_PAGES[step.key],
    meta: { step: step.key },
}));

/** Every page's address; exported for tests that mount a part of the app with its routes. */
export const routes: RouteRecordRaw[] = [
    { path: "/", redirect: "/classes" },
    { path: "/classes", component: ClassesPage },
    {
        path: "/classes/:id(\\d+)",
        component: ClassPage,
        props: (route) => ({ id: Number(route.params.id) }),
    },
    { path: "/modules", component: ModulesPage },
    {
        path: "/modules/:id(\\d+)",
        component: ModulePage,
        props: (route) => ({ id: Number(route.params.id) }),
    },
    { path: "/courses", component: CoursesPage },
    {
        path: "/courses/:id(\\d+)",
        component: CoursePage,
        props: (route) => ({ id: Number(route.params.id) }),
    },
    { path: "/exams", component: ExamsPage },
    {
        // The bare address opens the exam at its current step (ExamLayout decides).
        path: "/exams/:id(\\d+)",
        component: ExamLayout,
        props: (route) => ({ id: Number(route.params.id) }),
        children: examSteps,
    },
    {
        path: "/exercises/:id(\\d+)",
        component: ExercisePage,
        props: (route) => ({ id: Number(route.params.id) }),
    },
    {
        path: "/settings",
        component: SettingsPage,
        children: [
            { path: "", redirect: "/settings/general" },
            { path: "general", component: GeneralTab },
            { path: "ai", component: AiTab },
            { path: "exams", component: ExamsTab },
            { path: "developer", component: DeveloperTab },
            { path: ":unknown(.*)*", redirect: "/settings/general" },
        ],
    },
    // Placeholders until each area gets its real pages in a later milestone.
    {
        path: "/trash",
        component: PlaceholderPage,
        props: { titleKey: "nav.trash", kind: "trash" },
    },
    { path: "/:unknown(.*)*", redirect: "/classes" },
];

export const router = createRouter({ history: createWebHistory(), routes });
