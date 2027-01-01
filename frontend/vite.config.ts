import { fileURLToPath, URL } from "node:url";

import ui from "@nuxt/ui/vite";
import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vitest/config";

export default defineConfig({
    plugins: [
        vue(),
        ui({
            ui: { colors: { primary: "emerald", neutral: "zinc" } },
            // Bundle every icon used in .vue and .ts files (e.g. the undo toast's), so no icon
            // is loaded from the internet.
            icon: { clientBundle: { scan: { globInclude: ["src/**/*.{vue,ts}"] } } },
        }),
    ],
    resolve: {
        alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
    },
    server: {
        // `pnpm dev` serves the frontend and forwards API requests to the backend.
        // The page's own host name stays: TRACE refuses changes that come from another page.
        proxy: { "/api": { target: "http://127.0.0.1:8001", changeOrigin: false } },
    },
    test: {
        environment: "jsdom",
    },
});
