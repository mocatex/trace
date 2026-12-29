import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import { fetchStudentMarks } from "@/api/gradebook";
import { leaveClass, rejoinClass, type Student } from "@/api/students";
import { i18n } from "@/i18n";

import ClassStudents from "./ClassStudents.vue";

vi.mock("@/api/gradebook");
vi.mock("@/api/students"); // no real requests: the test decides what the backend "answers"

const STUDENTS: Student[] = [
    {
        id: 1,
        class_id: 3,
        last_name: "Frei",
        first_name: "Elias",
        left_at: "2026-11-02T08:00:00Z",
    },
    {
        id: 2,
        class_id: 3,
        last_name: "Keller",
        first_name: "Ben",
        left_at: null,
    },
    {
        id: 3,
        class_id: 3,
        last_name: "Müller",
        first_name: "Anna",
        left_at: null,
    },
];

let wrapper: VueWrapper | undefined;
const reload = vi.fn(() => Promise.resolve());

async function mountSection(students: Student[], archived = false): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(
            () => () => h(UApp, () => h(ClassStudents, { classId: 3, students, archived, reload })),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

function button(label: string): HTMLButtonElement | undefined {
    return [...document.querySelectorAll("button")].find((b) => b.textContent.trim() === label);
}

describe("ClassStudents", () => {
    beforeAll(async () => {
        await import("@nuxt/ui/components/Toast.vue"); // loaded on first use otherwise
    });
    beforeEach(() => {
        vi.mocked(leaveClass).mockResolvedValue();
        vi.mocked(rejoinClass).mockResolvedValue();
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("keeps students who left in place, greyed out, and counts them apart", async () => {
        const section = await mountSection(STUDENTS);
        const rows = section.findAll("tbody tr");

        expect(rows.map((row) => row.text())).toEqual([
            expect.stringContaining("Frei"),
            expect.stringContaining("Keller"),
            expect.stringContaining("Müller"),
        ]);
        expect(rows[0]?.text()).toContain("left");
        expect(rows[0]?.classes()).toContain("opacity-55");
        expect(rows[1]?.classes()).not.toContain("opacity-55");
        expect(section.find("h2").text()).toBe("Students2"); // "Students" and the badge: 2 active
        expect(section.text()).toContain("1 left the class");
    });

    it("marks only the selected students who are still there as left", async () => {
        const section = await mountSection(STUDENTS);
        const rows = section.findAll("tbody tr");
        await rows[0]?.trigger("click");
        await rows[1]?.trigger("click", { metaKey: true });

        expect(button("Back in the class (1)")).toBeDefined(); // each button counts its own
        button("Mark as left (1)")?.click();
        await flushPromises();

        expect(leaveClass).toHaveBeenCalledExactlyOnceWith([2]); // Frei has left already
        expect(reload).toHaveBeenCalled();
        expect(document.body.textContent).toContain("1 student marked as left");
    });

    it("opens the student panel with a double-click, also in an archived class", async () => {
        vi.mocked(fetchStudentMarks).mockReturnValue(new Promise(() => {})); // still loading
        const section = await mountSection(STUDENTS, true);
        section
            .findAll("tbody tr")[2]
            ?.element.dispatchEvent(new MouseEvent("click", { detail: 2, bubbles: true }));
        await flushPromises();
        expect(fetchStudentMarks).toHaveBeenCalledExactlyOnceWith(3);
        expect(document.querySelector("[role=dialog]")).not.toBeNull();
    });

    it("offers no changes in an archived class", async () => {
        await mountSection(STUDENTS, true);
        expect(button("Add student")).toBeUndefined();
        expect(button("Paste list")).toBeUndefined();
    });
});
