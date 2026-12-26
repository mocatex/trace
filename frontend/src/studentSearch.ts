/**
 * Finding a student by what the teacher types in the Students step's picker: forgiving, but
 * with the closest match always on top (Enter takes it).
 *
 * - Every typed word matches the start of a different word of the name, in any order:
 *   "an mü", "mü an" and "Müller, Anna" all find Anna Müller.
 * - Case, accents and the German spellings ä/ae, ö/oe, ü/ue, ß/ss don't matter.
 * - A typed word of 4 letters or more may have one typo (a wrong, missing, extra or swapped
 *   letter), one of 7 or more two: "mulelr" finds Müller.
 *
 * Ranking: whole words, then word starts, then a word containing what was typed (4 letters or
 * more), then typos;
 * among equals the list's order stays (by name, those who left last).
 *
 * Fast by design: each name is prepared once (cached), and a typed word is compared with a
 * name's words only as far as needed (a typo check stops as soon as it can't fit any more).
 */

/** Lower case, accents off, ß → ss, ae/oe/ue → a/o/u: "Müller", "Mueller" and "MULLER" are
 * all "muller". Typed text and names are folded the same way, so "Manuel" still finds Manuel. */
export function fold(text: string): string {
    return text
        .toLowerCase()
        .replaceAll("ß", "ss")
        .normalize("NFD")
        .replace(/\p{M}/gu, "")
        .replace(/([aou])e/g, "$1");
}

/** The folded words of `text`: letters and digits, split at anything else. */
export function words(text: string): string[] {
    return fold(text)
        .split(/[^\p{L}\p{N}]+/u)
        .filter((word) => word !== "");
}

const prepared = new Map<string, readonly string[]>();

/** The folded words of a name, prepared once per name. */
export function nameWords(name: string): readonly string[] {
    let found: readonly string[] | undefined = prepared.get(name);
    if (found === undefined) {
        found = words(name);
        prepared.set(name, found);
    }
    return found;
}

/** How many typos a typed word of this length may have. */
function typosAllowed(length: number): number {
    return length >= 7 ? 2 : length >= 4 ? 1 : 0;
}

/** Fewest edits (a wrong, missing, extra or swapped letter each) that turn `typed` into the
 * start of `word`; null if more than `limit`. */
export function typosToStart(typed: string, word: string, limit: number): number | null {
    const m: number = typed.length;
    const n: number = Math.min(word.length, m + limit); // a longer start needs too many edits
    let before: number[] = []; // row i - 2, for swapped letters (first used at i = 2)
    let previous: number[] = Array.from({ length: n + 1 }, (_, j) => j);
    for (let i = 1; i <= m; i++) {
        const current: number[] = [i];
        let least: number = i;
        for (let j = 1; j <= n; j++) {
            const same: boolean = typed[i - 1] === word[j - 1];
            let cost: number = Math.min(
                (previous[j] ?? 0) + 1,
                (current[j - 1] ?? 0) + 1,
                (previous[j - 1] ?? 0) + (same ? 0 : 1),
            );
            if (i > 1 && j > 1 && typed[i - 1] === word[j - 2] && typed[i - 2] === word[j - 1]) {
                cost = Math.min(cost, (before[j - 2] ?? 0) + 1);
            }
            current.push(cost);
            least = Math.min(least, cost);
        }
        if (least > limit) {
            return null; // the rest of the word can only add edits
        }
        before = previous;
        previous = current;
    }
    const best: number = Math.min(...previous);
    return best <= limit ? best : null;
}

/** How well a typed word fits one word of a name: 0 the whole word, 1 its start, 2 inside
 * it (4 letters or more), 3 or 4 its start with 1 or 2 typos; null not at all. */
export function wordFit(typed: string, word: string): number | null {
    if (word.startsWith(typed)) {
        return typed.length === word.length ? 0 : 1;
    }
    if (typed.length >= 4 && word.includes(typed)) {
        return 2; // from 4 letters on: shorter ones are inside too many names ("mul" in Samuel)
    }
    const limit: number = typosAllowed(typed.length);
    if (limit === 0) {
        return null;
    }
    const typos: number | null = typosToStart(typed, word, limit);
    return typos === null ? null : 2 + typos;
}

/** How well the typed words fit a name: each needs its own word of the name (the longest typed
 * word chooses first). [worst, sum] of the words' fits, or null if one doesn't fit. */
function nameFit(typed: readonly string[], name: readonly string[]): [number, number] | null {
    const used: boolean[] = name.map(() => false);
    let worst = 0;
    let sum = 0;
    for (const word of typed) {
        let best: number | null = null;
        let at = -1;
        for (const [index, candidate] of name.entries()) {
            if (used[index]) {
                continue;
            }
            const fit: number | null = wordFit(word, candidate);
            if (fit !== null && (best === null || fit < best)) {
                best = fit;
                at = index;
                if (fit === 0) {
                    break;
                }
            }
        }
        if (best === null) {
            return null;
        }
        used[at] = true;
        worst = Math.max(worst, best);
        sum += best;
    }
    return [worst, sum];
}

/** The `options` that fit what was typed, the best first; all of them, unchanged, while
 * nothing is typed. */
export function searchStudents<T extends { label: string }>(options: T[], typed: string): T[] {
    const query: string[] = words(typed).toSorted((a, b) => b.length - a.length);
    if (query.length === 0) {
        return options;
    }
    const found: { option: T; worst: number; sum: number; index: number }[] = [];
    for (const [index, option] of options.entries()) {
        const fit = nameFit(query, nameWords(option.label));
        if (fit !== null) {
            found.push({ option, worst: fit[0], sum: fit[1], index });
        }
    }
    found.sort((a, b) => a.worst - b.worst || a.sum - b.sum || a.index - b.index);
    return found.map((f) => f.option);
}
