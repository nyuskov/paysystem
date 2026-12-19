// @ts-check
import withNuxt from "./.nuxt/eslint.config.mjs";
import betterTailwindcss from "eslint-plugin-better-tailwindcss";
import { getDefaultAttributes } from "eslint-plugin-better-tailwindcss/api/defaults";

export default withNuxt(
  {
    rules: {
      "vue/no-multiple-template-root": "off",
      "vue/max-attributes-per-line": ["error", { singleline: 3 }],
      // Стиль согласован с Prettier-форматтером проекта
      "@stylistic/quotes": ["error", "double", { avoidEscape: true }],
      "@stylistic/semi": ["error", "always"],
      "@stylistic/comma-dangle": ["error", "always-multiline"],
      "@stylistic/arrow-parens": ["error", "always"],
      "vue/comma-dangle": ["error", "always-multiline"],
      "vue/singleline-html-element-content-newline": "off",
      "vue/html-closing-bracket-newline": "off",
    },
  },
  betterTailwindcss.configs["correctness-error"],
  {
    rules: {
      // В проекте есть собственные классы в <style scoped> (например, .saas-landing-page)
      "better-tailwindcss/no-unknown-classes": "off",
    },
  },
  {
    settings: {
      "better-tailwindcss": {
        entryPoint: "app/assets/css/main.css",
        attributes: [
          ...getDefaultAttributes(),
          ["^v-bind:ui$", [{ match: "objectValues" }]],
        ],
      },
    },
  },
);
