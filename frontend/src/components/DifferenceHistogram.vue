<script setup lang="ts">
/**
 * How many answers the AI was how far off (AI minus teacher): one column per point step, blue
 * where the AI gave less, gray where both agree, red where it gave more (M9 step 3).
 */
import { StackedBar } from "@unovis/ts/components/stacked-bar";
import VisAxis from "@unovis/vue/components/axis";
import VisStackedBar from "@unovis/vue/components/stacked-bar";
import VisTooltip from "@unovis/vue/components/tooltip";
import VisXYContainer from "@unovis/vue/containers/xy-container";
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import { useFormat } from "@/composables/useFormat";
import type { DifferenceBin } from "@/evaluationView";

const props = defineProps<{
    bins: DifferenceBin[];
    /** The bars' width in points: the smallest point step. */
    width: number;
}>();

const { t } = useI18n();
const format = useFormat();

const highest = computed<number>(() => Math.max(1, ...props.bins.map((b) => b.count)));
const differences = computed<number[]>(() => props.bins.map((b) => b.difference));
/** Half a bar beyond the outer bars, so they aren't cut in half. */
const domain = computed<[number, number]>(() => [
    Math.min(0, ...differences.value) - props.width / 2,
    Math.max(0, ...differences.value) + props.width / 2,
]);

function color(bin: DifferenceBin): string {
    if (bin.difference < 0) {
        return "var(--viz-less)";
    }
    return bin.difference > 0 ? "var(--viz-more)" : "var(--viz-same)";
}

function describe(bin: DifferenceBin): string {
    const n: number = bin.count;
    if (bin.difference === 0) {
        return t("evaluation.chart.same", { n }, n);
    }
    const points: string = format.points(Math.abs(bin.difference));
    return bin.difference > 0
        ? t("evaluation.chart.more", { n, points }, n)
        : t("evaluation.chart.less", { n, points }, n);
}

const triggers = {
    [StackedBar.selectors.bar]: (bin: DifferenceBin): string => describe(bin),
};
</script>

<template>
    <div class="trace-chart" data-difference-histogram>
        <VisXYContainer
            :height="300"
            :y-domain="[0, highest]"
            :padding="{ top: 8 }"
            :x-domain="domain"
        >
            <VisStackedBar
                :data="bins"
                :x="(b: DifferenceBin) => b.difference"
                :y="[(b: DifferenceBin) => b.count]"
                :color="color"
                :data-step="width"
                :bar-max-width="24"
                :bar-padding="0.1"
                :rounded-corners="4"
                cursor="default"
            />
            <VisAxis
                type="x"
                :label="t('evaluation.chart.difference')"
                :tick-values="differences"
                :tick-format="(v: number) => format.signed(v)"
                :grid-line="false"
            />
            <VisAxis
                type="y"
                :label="t('evaluation.chart.answers')"
                :tick-format="(v: number) => (Number.isInteger(v) ? String(v) : '')"
                :num-ticks="Math.min(highest, 5)"
            />
            <VisTooltip :triggers="triggers" />
        </VisXYContainer>
    </div>
</template>
