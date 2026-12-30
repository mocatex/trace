/** What a page can only ask the browser for; apart, so tests can stand in for it. */

/** Follows a trace:// link: the browser hands it to the helper on the computer. */
export function openLink(link: string): void {
    window.location.href = link;
}

export function reloadPage(): void {
    window.location.reload();
}
