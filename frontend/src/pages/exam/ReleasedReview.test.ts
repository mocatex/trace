import { flushPromises, shallowMount } from "@vue/test-utils";
import { expect, it, vi } from "vitest";

import type { Exam } from "@/api/exams";
import { fetchReview } from "@/api/review";
import ReviewTable from "@/components/ReviewTable.vue";
import { i18n } from "@/i18n";

import ReleasedReview from "./ReleasedReview.vue";

vi.mock("@/api/review");

it("loads the table again when a name was corrected in it", async () => {
    vi.mocked(fetchReview).mockResolvedValue({
        exercises: [],
        items: [],
        copies: [],
        absent: [],
    } as unknown as Awaited<ReturnType<typeof fetchReview>>);
    const exam = { id: 3, forms: [] } as unknown as Exam;
    const wrapper = shallowMount(ReleasedReview, {
        props: { exam },
        global: { plugins: [i18n] },
    });
    await flushPromises();
    expect(fetchReview).toHaveBeenCalledOnce();
    wrapper.getComponent(ReviewTable).vm.$emit("renamed");
    await flushPromises();
    expect(fetchReview).toHaveBeenCalledTimes(2);
});
