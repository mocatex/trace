import { createRouter, createWebHistory } from "vue-router";

import ClassesPage from "@/pages/ClassesPage.vue";
import ClassPage from "@/pages/ClassPage.vue";
import CoursePage from "@/pages/CoursePage.vue";
import CoursesPage from "@/pages/CoursesPage.vue";
import ExamPage from "@/pages/ExamPage.vue";
import ExamsPage from "@/pages/ExamsPage.vue";
import ExercisePage from "@/pages/ExercisePage.vue";
import ModulePage from "@/pages/ModulePage.vue";
import ModulesPage from "@/pages/ModulesPage.vue";
import PlaceholderPage from "@/pages/PlaceholderPage.vue";
import SettingsPage from "@/pages/SettingsPage.vue";

export const router = createRouter({
    history: createWebHistory(),
    routes: [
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
            path: "/exams/:id(\\d+)",
            component: ExamPage,
            props: (route) => ({ id: Number(route.params.id) }),
        },
        {
            path: "/exercises/:id(\\d+)",
            component: ExercisePage,
            props: (route) => ({ id: Number(route.params.id) }),
        },
        { path: "/settings", component: SettingsPage },
        // Placeholders until each area gets its real pages in a later milestone.
        {
            path: "/trash",
            component: PlaceholderPage,
            props: { titleKey: "nav.trash", kind: "trash" },
        },
        { path: "/:unknown(.*)*", redirect: "/classes" },
    ],
});
