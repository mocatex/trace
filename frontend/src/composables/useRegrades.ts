/**
 * "Grade again" of single answers, for the answer panel: sends them (with the teacher's note)
 * and follows each until its new grade is in, also when the panel shows another answer by then
 * or is closed.
 */
import { useToast } from "@nuxt/ui/composables";
import { onBeforeUnmount, ref, type Ref } from "vue";

import { fetchAnswerDetail, regradeAnswer, saveNote, type AnswerDetail } from "@/api/grading";
import { FINISHED } from "@/api/jobs";
import { POLL_MS } from "@/composables/useJob";
import { errorMessage } from "@/i18n";

/** While every re-grade is paused (e.g. until the usage limit resets), asking less often does. */
const PAUSED_POLL_MS: number = 15 * POLL_MS;

/** The answer is waiting for its new grade, or being graded. */
export function isRegrading(detail: AnswerDetail): boolean {
    return detail.regrading !== null && !FINISHED.includes(detail.regrading.status);
}

export interface Regrades {
    /** A note is being saved or an answer sent. */
    sending: Ref<boolean>;
    /** Saves the note if it changed, then sends the answer to the AI again. Whether it worked. */
    gradeAgain: (detail: AnswerDetail, note: string) => Promise<boolean>;
    /** The answer's grade is then out of date until it's graded again. */
    removeNote: (detail: AnswerDetail) => Promise<void>;
    /** Follows the answer if it's being graded again. Call it with every detail loaded. */
    follow: (detail: AnswerDetail) => void;
}

/** `show`: an answer's detail as it is now (it may not be the one on screen any more).
 * `changed`: an answer has a new grade or another note. */
export function useRegrades(show: (detail: AnswerDetail) => void, changed: () => void): Regrades {
    const toast = useToast();
    const sending = ref<boolean>(false);
    /** The answers followed, and whether each is paused. */
    const waiting = new Map<number, boolean>();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;

    function follow(detail: AnswerDetail): void {
        const id: number = detail.answer.sheet_id;
        if (isRegrading(detail)) {
            waiting.set(id, detail.regrading?.status === "paused");
            schedule();
        } else if (waiting.delete(id)) {
            changed();
        }
    }

    function schedule(): void {
        if (timer !== undefined || stopped || waiting.size === 0) {
            return;
        }
        const allPaused: boolean = [...waiting.values()].every(Boolean);
        timer = setTimeout(() => void poll(), allPaused ? PAUSED_POLL_MS : POLL_MS);
    }

    async function poll(): Promise<void> {
        const answers = await Promise.allSettled([...waiting.keys()].map(fetchAnswerDetail));
        timer = undefined;
        if (stopped) {
            return;
        }
        for (const answer of answers) {
            if (answer.status === "fulfilled") {
                show(answer.value);
                follow(answer.value);
            } // else: the backend is briefly unreachable, the next poll asks again
        }
        schedule();
    }

    async function send(action: () => Promise<void>): Promise<boolean> {
        if (sending.value) {
            return false;
        }
        sending.value = true;
        try {
            await action();
            return true;
        } catch (error: unknown) {
            toast.add({
                title: errorMessage(error),
                color: "error",
                icon: "i-lucide-circle-alert",
            });
            return false;
        } finally {
            sending.value = false;
        }
    }

    async function save(id: number, note: string): Promise<void> {
        show(await saveNote(id, note));
        changed();
    }

    function gradeAgain(detail: AnswerDetail, note: string): Promise<boolean> {
        const id: number = detail.answer.sheet_id;
        return send(async () => {
            if (note.trim() !== (detail.note ?? "")) {
                await save(id, note);
            }
            const sent: AnswerDetail = await regradeAnswer(id);
            show(sent);
            follow(sent);
        });
    }

    async function removeNote(detail: AnswerDetail): Promise<void> {
        await send(() => save(detail.answer.sheet_id, ""));
    }

    onBeforeUnmount(() => {
        stopped = true;
        clearTimeout(timer);
    });

    return { sending, gradeAgain, removeNote, follow };
}
