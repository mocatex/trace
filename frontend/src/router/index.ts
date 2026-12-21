import { createRouter, createWebHistory } from "vue-router";

import PlaceholderPage from "@/pages/PlaceholderPage.vue";

export const router = createRouter({
    history: createWebHistory(),
    routes: [
        { path: "/", redirect: "/classes" },
        // Placeholders until each area gets its real pages in a later milestone.
        { path: "/classes", component: PlaceholderPage, props: { titleKey: "nav.classes" } },
        { path: "/exams", component: PlaceholderPage, props: { titleKey: "nav.exams" } },
        { path: "/settings", component: PlaceholderPage, props: { titleKey: "nav.settings" } },
        { path: "/trash", component: PlaceholderPage, props: { titleKey: "nav.trash" } },
        { path: "/:unknown(.*)*", redirect: "/classes" },
    ],
});
