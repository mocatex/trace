import { watch } from "vue";
import { createI18n } from "vue-i18n";

import { ApiError } from "@/api/errors";

import de from "./de.json";
import en from "./en.json";

export type Locale = "en" | "de";
type MessageSchema = typeof en; // de.json must have every key of en.json

const STORAGE_KEY = "trace-locale";

// TRACE always starts in English; a switch to German is remembered in this browser.
const savedLocale: Locale = localStorage.getItem(STORAGE_KEY) === "de" ? "de" : "en";

export const i18n = createI18n<[MessageSchema], Locale, false>({
    // Composition API mode. vue-i18n 11 still defaults to the old mode; v12 drops the option.
    // eslint-disable-next-line @typescript-eslint/no-deprecated
    legacy: false,
    locale: savedLocale,
    fallbackLocale: "en",
    messages: { en, de },
});

watch(
    i18n.global.locale,
    (locale) => {
        localStorage.setItem(STORAGE_KEY, locale);
        document.documentElement.lang = locale;
    },
    { immediate: true },
);

/** The translated message for a failed request: `errors.<code>` (e.g. `errors.class_name_taken`),
 * or a general message for codes without their own text. */
export function errorMessage(error: unknown): string {
    const messages = i18n.global;
    if (error instanceof ApiError && messages.te(`errors.${error.code}`)) {
        return messages.t(`errors.${error.code}`);
    }
    return messages.t("errors.unexpected");
}
