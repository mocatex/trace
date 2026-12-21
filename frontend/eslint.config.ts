import { defineConfigWithVueTs, vueTsConfigs } from "@vue/eslint-config-typescript";
import skipFormatting from "eslint-config-prettier/flat";
import oxlint from "eslint-plugin-oxlint";
import pluginVue from "eslint-plugin-vue";

// ESLint runs the checks oxlint can't do yet (Vue templates, type-aware rules).
export default defineConfigWithVueTs(
    { name: "trace/files", files: ["**/*.{ts,vue}"] },
    { name: "trace/ignores", ignores: ["dist/", "**/*.d.ts"] },
    pluginVue.configs["flat/recommended"],
    vueTsConfigs.strictTypeChecked,
    // Turn off every rule oxlint already checks, so nothing is reported twice.
    ...oxlint.buildFromOxlintConfigFile(".oxlintrc.json"),
    // Turn off every formatting rule: oxfmt formats.
    skipFormatting,
);
