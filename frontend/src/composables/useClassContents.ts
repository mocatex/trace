import { useI18n } from "vue-i18n";

export interface ClassContents {
    students: number;
    courses: number;
    exams: number;
}

/** What's in a class: "22 students, 1 course", or "empty". */
export function useClassContents(): (contents: ClassContents) => string {
    const { t } = useI18n();
    return ({ students, courses, exams }) => {
        const parts: string[] = [
            ...(students > 0 ? [t("trash.students", { n: students }, students)] : []),
            ...(courses > 0 ? [t("trash.courses", { n: courses }, courses)] : []),
            ...(exams > 0 ? [t("trash.exams", { n: exams }, exams)] : []),
        ];
        return parts.join(", ") || t("trash.nothingInIt");
    };
}
