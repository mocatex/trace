import { api } from "./client";
import { send, sendVoid } from "./errors";
import type { components } from "./schema";

/** A class taking a module in a term, with both of them. */
export type Course = components["schemas"]["CourseOut"];
export type NewCourseInput = components["schemas"]["NewCourseIn"];
export type CourseInput = components["schemas"]["CourseIn"];

/** All courses of the active classes, or with `archived` those of the archived classes.
 * Newest term first, then by class and module. */
export function fetchCourses(archived: boolean): Promise<Course[]> {
    return send(api.GET("/api/courses", { params: { query: { archived } } }));
}

export function fetchCourse(id: number): Promise<Course> {
    return send(api.GET("/api/courses/{course_id}", { params: { path: { course_id: id } } }));
}

export function fetchCoursesOfClass(classId: number): Promise<Course[]> {
    return send(
        api.GET("/api/classes/{class_id}/courses", { params: { path: { class_id: classId } } }),
    );
}

/** Every class that takes or took the module, archived classes included. */
export function fetchCoursesOfModule(moduleId: number): Promise<Course[]> {
    return send(
        api.GET("/api/modules/{module_id}/courses", {
            params: { path: { module_id: moduleId } },
        }),
    );
}

/** For the course dialog: current school year, current and next semester, next school
 * year, e.g. ["2026/27", "HS26", "FS27", "2027/28"]. */
export function fetchTermSuggestions(): Promise<string[]> {
    return send(api.GET("/api/courses/term-suggestions"));
}

/** Refused (`course_exists`) if the class takes the module in this term already. */
export function createCourse(classId: number, course: NewCourseInput): Promise<Course> {
    return send(
        api.POST("/api/classes/{class_id}/courses", {
            params: { path: { class_id: classId } },
            body: course,
        }),
    );
}

export function editCourse(id: number, course: CourseInput): Promise<Course> {
    return send(
        api.PUT("/api/courses/{course_id}", { params: { path: { course_id: id } }, body: course }),
    );
}

/** All or none: refused (`course_has_exams`) if any of them has exams (from M2 on). */
export function deleteCourses(ids: number[]): Promise<void> {
    return sendVoid(api.POST("/api/courses/delete", { body: { ids } }));
}
