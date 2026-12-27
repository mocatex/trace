/** Where a problem with TRACE itself is reported: the issues of its repository on GitHub
 *  (public from version 0.1; decided with the teacher, 27.12.2026). */
export const ISSUES_URL = "https://github.com/mocatex/trace/issues";

/** A new issue with this title and text filled in; the reporter reads it before sending. */
export function newIssueUrl(title: string, body: string): string {
    const query = new URLSearchParams({ title, body });
    return `${ISSUES_URL}/new?${query.toString()}`;
}
