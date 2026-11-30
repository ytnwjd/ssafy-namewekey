import js from '@eslint/js'
import prettier from 'eslint-config-prettier/flat'
import vue from 'eslint-plugin-vue'
import { defineConfig, globalIgnores } from 'eslint/config'
import globals from 'globals'

export default defineConfig([
  globalIgnores(['dist/**']),
  {
    files: ['**/*.{js,vue}'],
    languageOptions: { globals: globals.browser },
  },
  {
    files: ['*.config.js', 'tests/**'],
    languageOptions: { globals: globals.node },
  },
  js.configs.recommended,
  ...vue.configs['flat/essential'],
  prettier,
])
