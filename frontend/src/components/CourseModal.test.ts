import UApp from "@nuxt/ui/components/App.vue";
import USelectMenu from "@nuxt/ui/components/SelectMenu.vue";
import ui from "@nuxt/ui/vue-plugin";
import { DOMWrapper, flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, type Component } from "vue";

import { fetchClasses } from "@/api/classes";
import { createCourse, fetchTermSuggestions, type Course } from "@/api/courses";
import { ApiError } from "@/api/errors";
import { createModule, fetchModules } from "@/api/modules";
import { i18n } from "@/i18n";

import CourseModal from "./CourseModal.vue";

// No real requests: each test decides what the backend "answers".
vi.mock("@/api/classes");
vi.mock("@/api/courses");
vi.mock("@/api/modules", async (original) => ({
    ...(await original<typeof import("@/api/modules")>()), // keeps MODULE_CODE_PATTERN
    fetchModules: vi.fn(),
    createModule: vi.fn(),
}));

const saved: Course = {
    id: 7,
    term: "2026/27",
    school_class: { id: 3, name: "INF23a", archived_at: null },
    module: { id: 1, code: "m319", name: "Applikationen", archived_at: null },
};

let wrapper: VueWrapper | undefined;

/** The dialog as the class page opens it: for class 3, open, inside UApp. */
async function openDialog(): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(CourseModal, { classId: 3, open: true }))),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

/** The module picker. (Its generic type hides `vm` from TypeScript, hence the cast.) */
function moduleSelect(dialog: VueWrapper): VueWrapper {
    return dialog.findComponent(USelectMenu as Component);
}

/** The dialog is teleported to the end of the page, so it's searched there. */
function button(label: string): DOMWrapper<HTMLButtonElement> {
    const found = [...document.querySelectorAll("button")].find(
        (b) => b.textContent.trim() === label,
    );
    if (!found) {
        throw new Error(`no button "${label}"`);
    }
    return new DOMWrapper(found);
}

describe("CourseModal", () => {
    beforeEach(() => {
        vi.mocked(fetchClasses).mockResolvedValue([
            {
                id: 3,
                name: "INF23a",
                student_count: 12,
                course_count: 1,
                exam_count: 0,
                created_at: "2026-08-01T08:00:00Z",
                archived_at: null,
            },
        ]);
        vi.mocked(fetchModules).mockResolvedValue([
            { id: 1, code: "m319", name: "Applikationen", archived_at: null, course_count: 1 },
        ]);
        vi.mocked(fetchTermSuggestions).mockResolvedValue(["2026/27", "HS26", "FS27", "2027/28"]);
        vi.mocked(createCourse).mockResolvedValue(saved);
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("creates a course from a module and a suggested term", async () => {
        const dialog = await openDialog();
        expect(document.body.textContent).toContain("For class INF23a");

        moduleSelect(dialog).vm.$emit("update:modelValue", 1); // choose m319
        await button("2026/27").trigger("click");
        await button("Create").trigger("click");
        await flushPromises();

        expect(createCourse).toHaveBeenCalledWith(3, { module_id: 1, term: "2026/27" });
        expect(dialog.findComponent(CourseModal).emitted("close")).toEqual([[saved]]);
    });

    it("creates a missing module together with the course", async () => {
        vi.mocked(createModule).mockResolvedValue({
            id: 9,
            code: "m431",
            name: "Aufträge im IT-Umfeld",
            archived_at: null,
        });
        const dialog = await openDialog();

        moduleSelect(dialog).vm.$emit("create", " m431 "); // "Create module m431"
        await flushPromises();
        const name = document.querySelector<HTMLInputElement>(
            'input[placeholder="Applikationen entwerfen und entwickeln"]',
        );
        if (!name) {
            throw new Error("no name field for the new module");
        }
        await new DOMWrapper(name).setValue("Aufträge im IT-Umfeld");
        await button("HS26").trigger("click");
        await button("Create").trigger("click");
        await flushPromises();

        expect(createModule).toHaveBeenCalledWith({ code: "m431", name: "Aufträge im IT-Umfeld" });
        expect(createCourse).toHaveBeenCalledWith(3, { module_id: 9, term: "HS26" });
    });

    it("shows why a course was refused and stays open", async () => {
        vi.mocked(createCourse).mockRejectedValue(new ApiError("course_exists"));
        const dialog = await openDialog();

        moduleSelect(dialog).vm.$emit("update:modelValue", 1);
        await button("2026/27").trigger("click");
        await button("Create").trigger("click");
        await flushPromises();

        expect(document.body.textContent).toContain(
            "The class takes this module in this term already.",
        );
        expect(dialog.findComponent(CourseModal).emitted("close")).toBeUndefined();
    });
});
