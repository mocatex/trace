import { createRouter, createWebHistory } from "vue-router";

import ClassesPage from "@/pages/ClassesPage.vue";
import ClassPage from "@/pages/ClassPage.vue";
import ModulesPage from "@/pages/ModulesPage.vue";
import PlaceholderPage from "@/pages/PlaceholderPage.vue";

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
        // Placeholders until each area gets its real pages in a later milestone.
        { path: "/exams", component: PlaceholderPage, props: { titleKey: "nav.exams" } },
        { path: "/settings", component: PlaceholderPage, props: { titleKey: "nav.settings" } },
        { path: "/trash", component: PlaceholderPage, props: { titleKey: "nav.trash" } },
        { path: "/:unknown(.*)*", redirect: "/classes" },
    ],
});
