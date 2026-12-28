<script setup lang="ts">
/**
 * The teacher's points against the AI's, one dot per pair of points (sized by how many
 * answers have it), with a dashed diagonal where both agree (M9 step 3). Dots above the
 * diagonal: the AI gave more.
 */
import { Scatter } from "@unovis/ts/components/scatter";
import VisAxis from "@unovis/vue/components/axis";
import VisLine from "@unovis/vue/components/line";
import VisScatter from "@unovis/vue/components/scatter";
import VisTooltip from "@unovis/vue/components/tooltip";
import VisXYContainer from "@unovis/vue/containers/xy-container";
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import { useFormat } from "@/composables/useFormat";
import type { ScatterPoint } from "@/evaluationView";

const props = defineProps<{
    points: ScatterPoint[];
    /** The axes' end: the highest maximum of the exercises shown. */
    max: number;
}>();

const { t } = useI18n();
const format = useFormat();

interface Corner {
    x: number;
    y: number;
}

const diagonal = computed<Corner[]>(() => [
    { x: 0, y: 0 },
    { x: props.max, y: props.max },
]);
const domain = computed<[number, number]>(() => [0, props.max]);
const ticks = computed<number>(() => Math.min(props.max, 6) + 1);

const triggers = {
    [Scatter.selectors.point]: (point: ScatterPoint): string =>
        t(
            "evaluation.chart.dot",
            {
                n: point.count,
                teacher: format.points(point.teacher),
                ai: format.points(point.ai),
            },
            point.count,
        ),
};
</script>

<template>
    <div class="trace-chart" data-points-scatter>
        <VisXYContainer :height="300" :x-domain="domain" :y-domain="domain" :padding="{ top: 8 }">
            <VisLine
                :data="diagonal"
                :x="(c: Corner) => c.x"
                :y="(c: Corner) => c.y"
                color="var(--ui-text-muted)"
                :line-width="1.5"
                :line-dash-array="[6, 4]"
            />
            <VisScatter
                :data="points"
                :x="(p: ScatterPoint) => p.teacher"
                :y="(p: ScatterPoint) => p.ai"
                :size="(p: ScatterPoint) => p.count"
                :size-range="[10, 28]"
                color="var(--viz-series-1)"
                stroke-color="var(--ui-bg)"
                :stroke-width="2"
                cursor="default"
            />
            <VisAxis
                type="x"
                :label="t('evaluation.chart.yourPoints')"
                :tick-format="(v: number) => format.points(v)"
                :num-ticks="ticks"
                :grid-line="false"
            />
            <VisAxis
                type="y"
                :label="t('evaluation.chart.aiPoints')"
                :tick-format="(v: number) => format.points(v)"
                :num-ticks="ticks"
            />
            <VisTooltip :triggers="triggers" />
        </VisXYContainer>
    </div>
</template>
