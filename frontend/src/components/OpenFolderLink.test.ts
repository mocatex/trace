import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { fetchExam, type Exam } from "@/api/exams";
import { fetchHealth, type DataFolder, type Health } from "@/api/health";
import { i18n } from "@/i18n";

import OpenFolderLink from "./OpenFolderLink.vue";

vi.mock("@/api/health");
vi.mock("@/api/exams");

const MAC: DataFolder = {
    system: "mac",
    path: "/Users/kim/TRACE-data",
    key: "42",
    can_update: false,
};

async function mountAt(path: string, folder: DataFolder | null): Promise<VueWrapper> {
    vi.mocked(fetchHealth).mockResolvedValue({ data_folder: folder } as Health);
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/:any(.*)*", component: { render: () => null } }],
    });
    await router.push(path);
    const wrapper = mount(OpenFolderLink, { global: { plugins: [i18n, ui, router] } });
    await flushPromises();
    return wrapper;
}

it("opens the scans of the exam that is open, otherwise the data folder", async () => {
    vi.mocked(fetchExam).mockResolvedValue({ exam_code: "M319-INF23A-01" } as Exam);
    const inExam = (await mountAt("/exams/12/review", MAC)).get("a");
    expect(inExam.attributes("href")).toBe("trace://open/42/scans/M319-INF23A-01");
    expect(inExam.text()).toBe("Scans in Finder");

    const elsewhere = (await mountAt("/exams", MAC)).get("a");
    expect(elsewhere.attributes("href")).toBe("trace://open/42");
    expect(elsewhere.text()).toBe("Show in Finder");
});

it("opens the data folder if the exam can't be found", async () => {
    vi.mocked(fetchExam).mockRejectedValue(new Error("gone"));
    expect((await mountAt("/exams/99", MAC)).get("a").attributes("href")).toBe("trace://open/42");
});

it("isn't there before the links are set up", async () => {
    expect((await mountAt("/exams/12", null)).find("a").exists()).toBe(false);
});
