<script setup lang="ts">
/**
 * The page strip: all pages of the exam's scans in order, cut into copies. Each copy is a box
 * with its number (and variant); a copy without the printed number of pages is marked, as are
 * set-aside pages (greyed) and pages TRACE turned. Double-click (or Enter) opens a page large.
 * Read-only for now: changing the copies comes with M3 step 5.
 */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import ScanPageImage from "@/components/ScanPageImage.vue";
import type { StripGroup, StripPage } from "@/scans";

export type StripSize = "s" | "m" | "l";

const props = defineProps<{
    groups: StripGroup[];
    pagesPerCopy: number | null;
    /** The exam's variants by form id; empty for a class exam (no variant badges). */
    variants: Map<number, string>;
    /** Upload names by id, for the tooltip of a page. */
    uploadNames: Map<number, string>;
    size: StripSize;
}>();
const emit = defineEmits<{ open: [pageId: number] }>();
const { t } = useI18n();

/** Page width in px; "l" shows the full page image instead of the small one. */
const WIDTH: Record<StripSize, number> = { s: 84, m: 136, l: 220 };
const width = computed<string>(() => `${String(WIDTH[props.size])}px`);

function mismatch(group: StripGroup): boolean {
    return (
        group.copy !== null && props.pagesPerCopy !== null && group.counted !== props.pagesPerCopy
    );
}

function variantOf(group: StripGroup): string | null {
    if (props.variants.size === 0 || group.copy === null) {
        return null;
    }
    const formId: number | null = group.copy.form_id;
    return formId === null ? null : (props.variants.get(formId) ?? null);
}

function alt(group: StripGroup, item: StripPage): string {
    if (group.number === null || item.place === null) {
        return t("scans.strip.setAside");
    }
    return `${t("scans.strip.copy", { n: group.number })}, ${t("scans.strip.pageOf", { n: item.place, total: group.counted })}`;
}

/** The native tooltip: where the page comes from, and what TRACE did with it. */
function tooltip(item: StripPage): string {
    const lines: string[] = [
        t("scans.strip.pdfPage", {
            name: props.uploadNames.get(item.page.upload_id) ?? "",
            n: item.page.source_index + 1,
        }),
    ];
    if (item.page.set_aside) {
        lines.push(t("scans.strip.setAside"));
    }
    if (item.page.auto_rotated) {
        lines.push(t("scans.strip.turned"));
    }
    lines.push(t("scans.strip.openHint"));
    return lines.join("\n");
}
</script>

<template>
    <div class="flex flex-wrap items-start gap-x-3 gap-y-4">
        <section
            v-for="group in groups"
            :id="group.copy ? `scan-copy-${String(group.copy.id)}` : undefined"
            :key="group.key"
            class="flex scroll-mt-24 flex-col gap-1.5 rounded-xl border p-2 transition-shadow"
            :class="
                mismatch(group)
                    ? 'border-warning/50 bg-warning/5'
                    : group.copy
                      ? 'border-default bg-elevated/40'
                      : 'border-dashed border-default'
            "
            :aria-label="
                group.number !== null
                    ? t('scans.strip.copy', { n: group.number })
                    : t('scans.strip.setAside')
            "
            data-copy
        >
            <header class="flex min-h-5 items-center gap-1.5 px-0.5 text-xs">
                <span
                    v-if="group.number !== null"
                    class="font-semibold text-highlighted tabular-nums"
                    >{{ t("scans.strip.copy", { n: group.number }) }}</span
                >
                <span v-else class="text-muted">{{ t("scans.strip.setAside") }}</span>
                <UBadge
                    v-if="variantOf(group) !== null"
                    :label="variantOf(group) ?? ''"
                    color="neutral"
                    variant="soft"
                    size="sm"
                />
                <UBadge
                    v-else-if="variants.size > 0 && group.copy"
                    :label="t('scans.strip.variantOpen')"
                    color="neutral"
                    variant="outline"
                    size="sm"
                />
                <span
                    v-if="mismatch(group)"
                    class="ms-auto flex items-center gap-1 font-medium text-warning tabular-nums"
                    :title="t('scans.warnings.copyPageCount', { expected: pagesPerCopy ?? 0 })"
                    data-mismatch
                >
                    <UIcon name="i-lucide-triangle-alert" class="size-3.5" />
                    {{ t("scans.strip.otherPageCount", { n: group.counted }, group.counted) }}
                </span>
            </header>
            <div class="flex flex-wrap gap-1.5">
                <button
                    v-for="item in group.pages"
                    :id="`scan-page-${String(item.page.id)}`"
                    :key="item.page.id"
                    type="button"
                    class="relative scroll-mt-24 overflow-hidden rounded-md ring-1 ring-default transition hover:ring-2 hover:ring-primary/50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
                    :style="{ width }"
                    :title="tooltip(item)"
                    :data-page="item.page.id"
                    @dblclick="emit('open', item.page.id)"
                    @keydown.enter.prevent="emit('open', item.page.id)"
                >
                    <ScanPageImage
                        :page="item.page"
                        :full="size === 'l'"
                        :alt="alt(group, item)"
                        :class="{ 'opacity-35 grayscale': item.page.set_aside }"
                    />
                    <span
                        v-if="item.place !== null"
                        class="absolute bottom-1 left-1 rounded bg-default/90 px-1 text-[11px] leading-4 font-medium text-toned tabular-nums shadow-xs"
                        >{{ item.place }}</span
                    >
                    <span
                        v-else
                        class="absolute inset-x-1 bottom-1 flex items-center justify-center gap-1 rounded bg-default/90 px-1 text-[11px] leading-4 text-muted"
                        data-set-aside
                    >
                        <UIcon name="i-lucide-eye-off" class="size-3 shrink-0" />
                        <span v-if="size !== 's'" class="truncate">{{
                            t("scans.strip.empty")
                        }}</span>
                    </span>
                    <span
                        v-if="item.page.auto_rotated"
                        class="absolute top-1 right-1 grid size-5 place-items-center rounded-full bg-info text-inverted shadow-xs"
                        data-turned
                    >
                        <UIcon name="i-lucide-rotate-cw" class="size-3" />
                    </span>
                </button>
            </div>
        </section>
    </div>
</template>
