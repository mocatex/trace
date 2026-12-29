/** The color behind a mark (Swiss scale, 6 is best): greens for good, yellow for a pass, orange
 * and red below 4. Dark text is readable on all of them, in the light and the dark look. */
const BANDS: readonly { from: number; color: string }[] = [
    { from: 5.5, color: "#7DD68C" }, // green
    { from: 5, color: "#ACDF87" }, // light green
    { from: 4.5, color: "#D6E67A" }, // yellow-green
    { from: 4, color: "#FBE26B" }, // yellow: passed
    { from: 3.5, color: "#FDB970" }, // orange
];
const LOWEST = "#F7968C"; // red

export const MARK_TEXT = "#1C1917";

export function markColor(mark: number): string {
    return BANDS.find((band) => mark >= band.from)?.color ?? LOWEST;
}
