<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import { fetchClasses, type ClassSummary } from "@/api/classes";
import { createCourse, editCourse, fetchTermSuggestions, type Course } from "@/api/courses";
import { createModule, fetchModules, MODULE_CODE_PATTERN, type ModuleSummary } from "@/api/modules";
import { errorMessage } from "@/i18n";

/**
 * Create a course, or edit `course`. A new course is opened from its class (`classId`, on
 * the class page) or from its module (`moduleId`, on the module page); the other side is
 * chosen here. A module that doesn't exist yet can be created right here, together with
 * the course. Closes with the saved course, or nothing.
 */
const props = defineProps<{ course?: Course; classId?: number; moduleId?: number }>();
const emit = defineEmits<{ close: [saved?: Course] }>();

const { t } = useI18n();

const classId = ref<number | undefined>(props.course?.school_class.id ?? props.classId);
const moduleId = ref<number | undefined>(props.course?.module.id ?? props.moduleId);
const term = ref<string>(props.course?.term ?? "");
/** Set after "Create m431": the module is created when the course is saved. */
const newModule = ref<{ code: string; name: string } | null>(null);
const moduleSearch = ref<string>("");

const classes = ref<ClassSummary[]>([]);
const modules = ref<ModuleSummary[]>([]);
const suggestions = ref<string[]>([]);
const error = ref<string>();
const saving = ref<boolean>(false);

/** Editing can change everything (while the course has no exams); a new course keeps the
 * side it was opened from. */
const chooseClass = computed<boolean>(() => props.course !== undefined || !props.classId);
const chooseModule = computed<boolean>(() => props.course !== undefined || !props.moduleId);

onMounted(async () => {
    try {
        [classes.value, modules.value, suggestions.value] = await Promise.all([
            fetchClasses(false),
            fetchModules(false),
            fetchTermSuggestions(),
        ]);
    } catch (caught: unknown) {
        error.value = errorMessage(caught);
    }
});

interface Choice {
    label: string;
    description?: string;
    value: number;
}

/** Active classes and modules; when editing, the course's own one too (it may be archived). */
const classChoices = computed<Choice[]>(() => {
    const choices: Choice[] = classes.value.map((c) => ({ label: c.name, value: c.id }));
    const own = props.course?.school_class;
    return own && !choices.some((c) => c.value === own.id)
        ? [{ label: own.name, value: own.id }, ...choices]
        : choices;
});
const moduleChoices = computed<Choice[]>(() => {
    const choices: Choice[] = modules.value.map((m) => ({
        label: m.code,
        description: m.name ?? undefined,
        value: m.id,
    }));
    const own = props.course?.module;
    return own && !choices.some((m) => m.value === own.id)
        ? [{ label: own.code, description: own.name ?? undefined, value: own.id }, ...choices]
        : choices;
});

/** The title's second line: what the new course belongs to. */
const description = computed<string | undefined>(() => {
    if (props.course) {
        return undefined;
    }
    const schoolClass = classes.value.find((c) => c.id === props.classId);
    const module = modules.value.find((m) => m.id === props.moduleId);
    if (schoolClass) {
        return t("courses.forClass", { name: schoolClass.name });
    }
    return module ? t("courses.forModule", { code: module.code }) : undefined;
});

/** "Create m431" is offered for a valid code that no active module has (case ignored). */
const canCreateModule = computed<boolean>(() => {
    const code: string = moduleSearch.value.trim();
    return (
        MODULE_CODE_PATTERN.test(code) &&
        !modules.value.some((m) => m.code.toLowerCase() === code.toLowerCase())
    );
});

function startNewModule(code: string): void {
    newModule.value = { code: code.trim(), name: "" };
    moduleId.value = undefined;
}

const complete = computed<boolean>(
    () =>
        classId.value !== undefined &&
        (moduleId.value !== undefined || newModule.value !== null) &&
        term.value.trim() !== "",
);

async function save(): Promise<void> {
    if (!complete.value || classId.value === undefined) {
        return;
    }
    saving.value = true;
    error.value = undefined;
    try {
        if (newModule.value) {
            const created = await createModule({
                code: newModule.value.code,
                name: newModule.value.name.trim() || null,
            });
            // If the course itself is refused below, the module stays chosen for a retry.
            modules.value = [...modules.value, { ...created, course_count: 0 }];
            moduleId.value = created.id;
            newModule.value = null;
        }
        if (moduleId.value === undefined) {
            return;
        }
        const course = { module_id: moduleId.value, term: term.value.trim() };
        const saved: Course = props.course
            ? await editCourse(props.course.id, { ...course, class_id: classId.value })
            : await createCourse(classId.value, course);
        emit("close", saved);
    } catch (caught: unknown) {
        error.value = errorMessage(caught); // e.g. "The class takes this module in this term already."
    } finally {
        saving.value = false;
    }
}
</script>

<template>
    <UModal
        :title="course ? t('courses.editTitle') : t('courses.new')"
        :description="description"
        :close="{ onClick: () => emit('close') }"
    >
        <template #body>
            <form id="course-form" class="flex flex-col gap-5" @submit.prevent="save">
                <UFormField v-if="chooseClass" :label="t('courses.class')" required>
                    <USelectMenu
                        v-model="classId"
                        :items="classChoices"
                        value-key="value"
                        :placeholder="t('courses.chooseClass')"
                        :search-input="{ placeholder: t('common.search') }"
                        class="w-full"
                    />
                </UFormField>

                <UFormField
                    v-if="chooseModule"
                    :label="t('courses.module')"
                    :help="newModule ? undefined : t('courses.moduleHelp')"
                    required
                >
                    <div
                        v-if="newModule"
                        class="flex flex-col gap-3 rounded-lg border border-default bg-elevated/40 p-3"
                    >
                        <div class="flex items-center justify-between gap-2">
                            <span class="flex items-center gap-2">
                                <UBadge
                                    :label="t('courses.newModuleBadge')"
                                    color="primary"
                                    variant="soft"
                                    size="sm"
                                />
                                <span class="font-medium text-highlighted">
                                    {{ newModule.code }}
                                </span>
                            </span>
                            <UButton
                                :label="t('courses.otherModule')"
                                color="neutral"
                                variant="ghost"
                                size="xs"
                                @click="newModule = null"
                            />
                        </div>
                        <UFormField
                            :label="t('courses.newModuleName')"
                            :hint="t('modules.nameHelp')"
                        >
                            <UInput
                                v-model="newModule.name"
                                placeholder="Applikationen entwerfen und entwickeln"
                                autofocus
                                class="w-full"
                            />
                        </UFormField>
                    </div>
                    <USelectMenu
                        v-else
                        v-model="moduleId"
                        v-model:search-term="moduleSearch"
                        :items="moduleChoices"
                        value-key="value"
                        :placeholder="t('courses.chooseModule')"
                        :filter-fields="['label', 'description']"
                        :create-item="canCreateModule ? 'always' : false"
                        :search-input="{ placeholder: t('courses.moduleSearch') }"
                        class="w-full"
                        @create="startNewModule"
                    >
                        <template #create-item-label="{ item }">
                            {{ t("courses.createModule", { code: item.trim() }) }}
                        </template>
                    </USelectMenu>
                </UFormField>

                <UFormField :label="t('courses.term')" :help="t('courses.termHelp')" required>
                    <UInput v-model="term" placeholder="2026/27" :maxlength="20" class="w-full" />
                    <div class="mt-2 flex flex-wrap gap-1.5">
                        <UButton
                            v-for="suggestion in suggestions"
                            :key="suggestion"
                            :label="suggestion"
                            :color="term === suggestion ? 'primary' : 'neutral'"
                            :variant="term === suggestion ? 'soft' : 'outline'"
                            size="xs"
                            @click="term = suggestion"
                        />
                    </div>
                </UFormField>

                <UAlert v-if="error" color="error" variant="subtle" :title="error" />
            </form>
        </template>
        <template #footer>
            <div class="flex w-full justify-end gap-2">
                <UButton
                    color="neutral"
                    variant="ghost"
                    :label="t('common.cancel')"
                    @click="emit('close')"
                />
                <UButton
                    type="submit"
                    form="course-form"
                    :label="course ? t('common.save') : t('common.create')"
                    :loading="saving"
                    :disabled="!complete"
                />
            </div>
        </template>
    </UModal>
</template>
