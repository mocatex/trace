import "./assets/main.css";
import ui from "@nuxt/ui/vue-plugin";
import { createPinia } from "pinia";
import { createApp } from "vue";

import App from "./App.vue";
import { i18n } from "./i18n";
import { markMissingFiles } from "./missingFiles";
import { router } from "./router";

markMissingFiles();

// vue-i18n must be registered before Nuxt UI (see Nuxt UI's i18n guide).
createApp(App).use(router).use(createPinia()).use(i18n).use(ui).mount("#app");
