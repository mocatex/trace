<script setup lang="ts">
/**
 * The Students step: every copy in the order of the page strip, with its name box cut from it,
 * its student and (with variants) its variant; below, the students of the class without a
 * copy, each with "Absent".
 *
 * Keyboard first: type a few letters, Enter takes the student and goes on to the next copy
 * without one. Every change is saved at once; Cmd/Ctrl+Z undoes the changes made here, last
 * first. Names are only shown here: the AI never gets them.
 */
import type { ContextMenuItem, SelectItem } from "@nuxt/ui";
import { useEventListener, useLocalStorage } from "@vueuse/core";
import { computed, nextTick, ref } from "vue";
import { useI18n } from "vue-i18n";

import { ApiError } from "@/api/errors";
import type { Exam } from "@/api/exams";
import {
    bringBackCopy,
    fetchMatching,
    matchCopies,
    setAbsent,
    setCopyAside,
    setVariant,
    type CopyMatch,
    type Matching,
    type Moved,
    type SetAside,
    type StudentMatch,
} from "@/api/matching";
import { fetchScans, type Scans } from "@/api/scans";
import EmptyState from "@/components/EmptyState.vue";
import ScanPageViewer, { type ViewerPage } from "@/components/ScanPageViewer.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import StudentPicker from "@/components/StudentPicker.vue";
import { useConfirm } from "@/composables/useConfirm";
import { useResource } from "@/composables/useResource";
import { useUndo } from "@/composables/useUndo";
import { courseArchived } from "@/examState";
import { errorMessage } from "@/i18n";
import { nextWithout, studentName, studentOptions, withoutCopy } from "@/matching";
import { paths } from "@/router/paths";

const props = defineProps<{ exam: Exam }>();
const emit = defineEmits<{ changed: [] }>();
const { t } = useI18n();
const toast = useToast();
const overlay = useOverlay();
const confirm = useConfirm();
const undo = useUndo();

const matching = useResource<Matching>(() => fetchMatching(props.exam.id));
void matching.reload();

const changeable = computed<boolean>(
    () => props.exam.status === "ingest" && !courseArchived(props.exam.course),
);
const copies = computed<CopyMatch[]>(() => matching.data.value?.copies ?? []);
const students = computed<StudentMatch[]>(() => matching.data.value?.students ?? []);
const byId = computed<Map<number, StudentMatch>>(
    () => new Map(students.value.map((s) => [s.id, s])),
);
const withoutStudent = computed<number>(
    () => copies.value.filter((c) => c.student_id === null).length,
);
const missing = computed<StudentMatch[]>(() => withoutCopy(students.value));

/** Only the copies without a student; remembered in the browser. */
const onlyOpen = useLocalStorage<boolean>("trace-students-only-open", false);
const shown = computed<CopyMatch[]>(() =>
    onlyOpen.value ? copies.value.filter((c) => c.student_id === null) : copies.value,
);

const variants = computed<SelectItem[]>(() =>
    props.exam.forms.length > 1
        ? props.exam.forms.map((f) => ({
              label: t("exams.variant", { label: f.label ?? "" }),
              value: f.id,
          }))
        : [],
);

async function reload(): Promise<void> {
    await matching.reload();
    emit("changed");
}

function showError(error: unknown): void {
    toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
}

// ---- Undo (Cmd/Ctrl+Z) ----

/** The opposite of each change made here, last on top. */
const history: (() => Promise<unknown>)[] = [];

useEventListener(window, "keydown", (event: KeyboardEvent) => {
    const withCmd: boolean = event.metaKey || event.ctrlKey;
    if (
        event.defaultPrevented ||
        !withCmd ||
        event.shiftKey ||
        event.altKey ||
        event.key.toLowerCase() !== "z" ||
        !changeable.value ||
        typing(event.target) ||
        document.querySelector("[role='dialog'], [role='menu'], [role='listbox']") !== null
    ) {
        return;
    }
    const last = history.pop();
    if (last === undefined) {
        return;
    }
    event.preventDefault();
    void (async () => {
        try {
            await last();
            toast.add({ title: t("matching.undone"), icon: "i-lucide-undo-2" });
        } catch (error: unknown) {
            showError(error);
        }
        await reload();
    })();
});

/** Text typed into a field: Cmd+Z undoes the typing there. */
function typing(target: EventTarget | null): boolean {
    return (
        target instanceof HTMLTextAreaElement ||
        (target instanceof HTMLInputElement &&
            target.value !== "" &&
            target.closest("[data-picker]") === null)
    );
}

// ---- Students ----

/** Copy id → the student just taken from it for another copy, until it gets one again. */
const movedAway = ref<Map<number, Moved>>(new Map());
const pickers = new Map<number, { focus: () => void }>();

function setPicker(copyId: number, picker: unknown): void {
    if (picker === null) {
        pickers.delete(copyId);
    } else {
        pickers.set(copyId, picker as { focus: () => void });
    }
}

async function pick(copy: CopyMatch, studentId: number | null): Promise<void> {
    const before: number | null = copy.student_id;
    if (before === studentId) {
        return;
    }
    try {
        const moved: Moved[] = await matchCopies(props.exam.id, [
            { copy_id: copy.id, student_id: studentId },
        ]);
        const notes = new Map(movedAway.value);
        notes.delete(copy.id);
        for (const m of moved) {
            notes.set(m.from_copy, m);
        }
        movedAway.value = notes;
        history.push(() =>
            matchCopies(props.exam.id, [
                { copy_id: copy.id, student_id: before },
                ...moved.map((m) => ({ copy_id: m.from_copy, student_id: m.student_id })),
            ]),
        );
    } catch (error: unknown) {
        showError(error);
    }
    await reload();
    if (studentId !== null) {
        const next: number | null = nextWithout(copies.value, copy.id);
        await nextTick();
        if (next !== null) {
            pickers.get(next)?.focus();
        }
    }
}

function movedNote(copy: CopyMatch): string | null {
    const moved: Moved | undefined = movedAway.value.get(copy.id);
    const student: StudentMatch | undefined = moved && byId.value.get(moved.student_id);
    const to: CopyMatch | undefined = moved && copies.value.find((c) => c.id === moved.to_copy);
    if (copy.student_id !== null || !student || !to) {
        return null;
    }
    return t("matching.movedTo", { name: studentName(student), n: to.number });
}

async function toggleAbsent(student: StudentMatch, absent: boolean): Promise<void> {
    try {
        await setAbsent(props.exam.id, student.id, absent);
        history.push(() => setAbsent(props.exam.id, student.id, !absent));
    } catch (error: unknown) {
        showError(error);
    }
    await reload();
}

// ---- Variants ----

async function chooseVariant(copy: CopyMatch, formId: number): Promise<void> {
    const before: number | null = copy.form_id;
    if (before === formId) {
        return;
    }
    try {
        await setVariant(copy.id, formId);
    } catch (error: unknown) {
        if (!(error instanceof ApiError && error.code === "copy_has_own_regions")) {
            showError(error);
            await reload();
            return;
        }
        const yes: boolean = await confirm({
            title: t("matching.variantRegions.title", { n: copy.number }),
            description: t("matching.variantRegions.description", copy.own_regions),
            confirmLabel: t("matching.variantRegions.confirm"),
        });
        try {
            if (yes) {
                await setVariant(copy.id, formId, true);
            }
        } catch (again: unknown) {
            showError(again);
        }
        if (!yes) {
            await reload();
            return;
        }
    }
    if (before !== null) {
        history.push(() => setVariant(copy.id, before, true));
    }
    await reload();
}

// ---- A copy's menu ----

function menu(copy: CopyMatch): ContextMenuItem[][] {
    const groups: ContextMenuItem[][] = [
        [
            {
                label: t("matching.showCopy"),
                icon: "i-lucide-maximize-2",
                onSelect: () => void openCopy(copy),
            },
        ],
    ];
    if (changeable.value) {
        groups.push([
            ...(copy.student_id !== null
                ? [
                      {
                          label: t("matching.removeStudent"),
                          icon: "i-lucide-user-x",
                          onSelect: () => void pick(copy, null),
                      },
                  ]
                : []),
            {
                label: t("matching.notAStudentsCopy"),
                icon: "i-lucide-file-x",
                color: "error" as const,
                onSelect: () => void setAside(copy),
            },
        ]);
    }
    return groups;
}

async function setAside(copy: CopyMatch): Promise<void> {
    let gone: SetAside | undefined;
    await undo.changeNow({
        done: t("matching.setAside", { n: copy.number }),
        run: async () => {
            gone = await setCopyAside(copy.id);
        },
        undo: async () => {
            if (gone !== undefined) {
                await bringBackCopy(props.exam.id, gone);
            }
        },
        after: reload,
    });
}

/** The copy's pages, large. */
async function openCopy(copy: CopyMatch): Promise<void> {
    let scans: Scans;
    try {
        scans = await fetchScans(props.exam.id);
    } catch (error: unknown) {
        showError(error);
        return;
    }
    const pages = new Map(scans.pages.map((p) => [p.id, p]));
    const files = new Map(scans.uploads.map((u) => [u.id, u.original_name]));
    const shownPages: ViewerPage[] = copy.page_ids.flatMap((id, index) => {
        const page = pages.get(id);
        return page
            ? [
                  {
                      page,
                      title: `${t("scans.strip.copy", { n: copy.number })} · ${t("scans.strip.pageOf", { n: index + 1, total: copy.page_ids.length })}`,
                      description: t("scans.strip.pdfPage", {
                          name: files.get(page.upload_id) ?? "",
                          n: page.source_index + 1,
                      }),
                  },
              ]
            : [];
    });
    const first = shownPages[0];
    if (first) {
        void overlay
            .create(ScanPageViewer, { destroyOnClose: true })
            .open({ pages: () => shownPages, startId: first.page.id }).result;
    }
}
</script>

<template>
    <div class="flex flex-col gap-6">
        <div
            v-if="matching.data.value && copies.length === 0"
            class="flex flex-col items-center gap-4"
        >
            <EmptyState icon="i-lucide-user-check" :text="t('matching.noCopies')" class="w-full" />
            <UButton
                icon="i-lucide-scan-line"
                color="neutral"
                variant="outline"
                :label="t('regions.toScans')"
                :to="paths.exam(exam.id, 'scans')"
            />
        </div>

        <template v-else-if="matching.data.value">
            <div class="flex flex-wrap items-center justify-between gap-3">
                <p class="text-toned tabular-nums" data-summary>
                    {{
                        t("matching.summary", {
                            done: copies.length - withoutStudent,
                            total: copies.length,
                        })
                    }}
                    <template v-if="missing.length > 0">
                        · {{ t("matching.missingCount", missing.length) }}
                    </template>
                </p>
                <USwitch v-model="onlyOpen" :label="t('matching.onlyOpen')" />
            </div>

            <UAlert
                v-if="!matching.data.value.name_box"
                icon="i-lucide-id-card"
                color="warning"
                variant="soft"
                :title="t('matching.noNameBox.title')"
                :description="t('matching.noNameBox.description')"
                :actions="[
                    {
                        label: t('matching.noNameBox.action'),
                        icon: 'i-lucide-crop',
                        color: 'neutral',
                        variant: 'outline',
                        to: paths.exam(exam.id, 'regions'),
                    },
                ]"
            />

            <p v-if="shown.length === 0" class="text-muted">{{ t("matching.allMatched") }}</p>
            <ul v-else class="flex flex-col gap-2" :aria-label="t('steps.students')">
                <li v-for="copy in shown" :key="copy.id">
                    <UContextMenu :items="menu(copy)">
                        <div
                            class="grid grid-cols-[4.5rem_auto_minmax(14rem,1fr)_auto] items-center gap-3 rounded-lg p-2 ring-1"
                            :class="
                                copy.student_id === null
                                    ? 'bg-warning/5 ring-warning/40'
                                    : 'ring-default'
                            "
                            :data-copy="copy.id"
                        >
                            <div class="flex flex-col leading-tight">
                                <span class="font-medium text-highlighted tabular-nums">
                                    {{ t("scans.strip.copy", { n: copy.number }) }}
                                </span>
                                <span class="text-xs text-muted tabular-nums">
                                    {{ t("matching.pages", copy.page_ids.length) }}
                                </span>
                            </div>
                            <button
                                type="button"
                                class="flex h-14 w-fit max-w-88 min-w-40 items-center overflow-hidden rounded-md bg-white ring-1 ring-default transition hover:ring-primary"
                                :aria-label="t('matching.showCopyOf', { n: copy.number })"
                                @click="openCopy(copy)"
                            >
                                <img
                                    v-if="copy.name_url"
                                    :src="copy.name_url"
                                    :alt="t('matching.nameOf', { n: copy.number })"
                                    class="h-full w-auto max-w-full object-contain object-left"
                                    loading="lazy"
                                    data-name
                                />
                                <span v-else class="px-3 text-sm text-muted">
                                    {{ t("matching.noName") }}
                                </span>
                            </button>
                            <div class="flex min-w-0 items-center gap-2">
                                <div class="flex min-w-0 flex-1 flex-col gap-1">
                                    <StudentPicker
                                        :ref="(el) => setPicker(copy.id, el)"
                                        :options="studentOptions(students, copies, copy.id)"
                                        :model-value="copy.student_id"
                                        :disabled="!changeable"
                                        :label="t('matching.studentOf', { n: copy.number })"
                                        @pick="pick(copy, $event)"
                                    />
                                    <p
                                        v-if="movedNote(copy)"
                                        class="text-xs text-warning"
                                        data-moved
                                    >
                                        {{ movedNote(copy) }}
                                    </p>
                                </div>
                                <USelect
                                    v-if="variants.length > 0"
                                    :model-value="copy.form_id ?? undefined"
                                    :items="variants"
                                    :placeholder="t('matching.chooseVariant')"
                                    :disabled="!changeable"
                                    :color="copy.form_id === null ? 'warning' : 'neutral'"
                                    :highlight="copy.form_id === null"
                                    class="w-32"
                                    :aria-label="t('matching.variantOf', { n: copy.number })"
                                    @update:model-value="chooseVariant(copy, Number($event))"
                                />
                            </div>
                            <UDropdownMenu :items="menu(copy)">
                                <UButton
                                    icon="i-lucide-ellipsis-vertical"
                                    color="neutral"
                                    variant="ghost"
                                    :aria-label="t('matching.menuOf', { n: copy.number })"
                                />
                            </UDropdownMenu>
                        </div>
                    </UContextMenu>
                </li>
            </ul>

            <section v-if="missing.length > 0" class="flex flex-col gap-3">
                <SectionTitle :count="missing.length">{{ t("matching.missing") }}</SectionTitle>
                <p class="text-sm text-muted">{{ t("matching.missingHelp") }}</p>
                <ul class="flex flex-col divide-y divide-default rounded-lg ring-1 ring-default">
                    <li
                        v-for="student in missing"
                        :key="student.id"
                        class="flex items-center justify-between gap-3 px-3 py-2"
                        :data-student="student.id"
                    >
                        <span :class="student.absent ? 'text-muted' : 'text-highlighted'">
                            {{ studentName(student) }}
                        </span>
                        <USwitch
                            :model-value="student.absent"
                            :label="t('matching.absent')"
                            :disabled="!changeable"
                            @update:model-value="toggleAbsent(student, $event)"
                        />
                    </li>
                </ul>
            </section>
        </template>
    </div>
</template>
