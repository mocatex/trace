/** The tabs of Settings, in their order; each is a page under /settings/<tab>. */
export const SETTINGS_TABS = ["general", "ai", "exams", "developer"] as const;
export type SettingsTab = (typeof SETTINGS_TABS)[number];
