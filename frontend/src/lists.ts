/** A copy of `items` with the item at `from` moved to `to` (indexes before the move). */
export function moved<T>(items: readonly T[], from: number, to: number): T[] {
    const result: T[] = [...items];
    const [item] = result.splice(from, 1);
    if (item !== undefined) {
        result.splice(to, 0, item);
    }
    return result;
}
