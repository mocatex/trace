import { api } from "./client";
import { send } from "./errors";
import type { components } from "./schema";

/** A class taking a module in a term, with both of them. */
export type Course = components["schemas"]["CourseOut"];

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
