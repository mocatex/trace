/**
 * Pictures whose file was deleted from the data folder (e.g. scans, in Finder) show "File
 * missing" in their place, on every page: one listener for all of them, as each `<img>` would
 * otherwise need its own.
 */
import { i18n } from "@/i18n";

/** A dashed box with the text, stretched into whatever shape the picture had. */
function placeholder(text: string): string {
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="320" height="120" viewBox="0 0 320 120">
<rect x="2" y="2" width="316" height="116" rx="8" fill="#f4f4f5" stroke="#a1a1aa" stroke-width="2" stroke-dasharray="8 6"/>
<text x="160" y="67" font-family="system-ui, sans-serif" font-size="22" text-anchor="middle" fill="#52525b">${text}</text>
</svg>`;
    return `data:image/svg+xml,${encodeURIComponent(svg)}`;
}

/** Only if the backend says the file is gone: a picture can also fail while TRACE restarts. */
async function check(image: HTMLImageElement): Promise<void> {
    const url: string = image.src;
    try {
        const { status } = await fetch(url);
        if (status !== 404 || image.src !== url) {
            return; // or the page shows another picture there by now
        }
    } catch {
        return; // not reachable: the sidebar says so
    }
    const text: string = i18n.global.t("common.fileMissing");
    image.src = placeholder(text);
    image.title = text;
}

export function markMissingFiles(): void {
    document.addEventListener(
        "error",
        ({ target }) => {
            if (
                target instanceof HTMLImageElement &&
                new URL(target.src, location.href).pathname.startsWith("/api/")
            ) {
                void check(target);
            }
        },
        { capture: true }, // an image's error doesn't bubble
    );
}
