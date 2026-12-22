import { api } from "./client";
import { send } from "./errors";
import type { components } from "./schema";

export type MarkScale = components["schemas"]["MarkScaleOut"];

export interface MarkScaleQuery {
    pointsForTopMark: number;
    /** Points needed are given in multiples of it. */
    pointStep: number;
    /** Also give the mark for these points. */
    points?: number;
}

/** Mark scales fetched before. The answer depends only on the question, so it never goes
 * stale; the oldest are dropped once there are many. */
const known = new Map<string, MarkScale>();
const MAX_KNOWN = 200;

function keyOf(query: MarkScaleQuery): string {
    return `${String(query.pointsForTopMark)}|${String(query.pointStep)}|${String(query.points)}`;
}

/** A mark scale fetched before, without waiting for the backend; undefined if it wasn't. */
export function knownMarkScale(query: MarkScaleQuery): MarkScale | undefined {
    return known.get(keyOf(query));
}

/** The points needed for each half mark, and the mark for `points`; computed by the
 * backend, so the rounding rules exist only once. */
export async function fetchMarkScale(query: MarkScaleQuery): Promise<MarkScale> {
    const key: string = keyOf(query);
    const before: MarkScale | undefined = known.get(key);
    if (before) {
        return before;
    }
    const scale: MarkScale = await send(
        api.GET("/api/mark-scale", {
            params: {
                query: {
                    points_for_top_mark: query.pointsForTopMark,
                    point_step: query.pointStep,
                    points: query.points,
                },
            },
        }),
    );
    if (known.size >= MAX_KNOWN) {
        const oldest: string | undefined = known.keys().next().value;
        if (oldest !== undefined) {
            known.delete(oldest);
        }
    }
    known.set(key, scale);
    return scale;
}

/** Fetches a mark table in the background, so it shows at once when it's needed. Errors
 * are left to whoever shows the table. */
export function prefetchMarkScale(query: MarkScaleQuery): void {
    if (query.pointsForTopMark > 0 && !known.has(keyOf(query))) {
        fetchMarkScale(query).catch(() => undefined);
    }
}
