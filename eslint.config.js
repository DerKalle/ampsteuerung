// Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
const js = require('@eslint/js');
const globals = require('globals');

module.exports = [
  { ignores: ['web/neu/**', 'node_modules/**'] },
  js.configs.recommended,
  {
    files: ['programm/ui/**/*.js', 'web/**/*.js'],
    languageOptions: { sourceType: 'module', globals: globals.browser },
    rules: {
      'one-var': ['error', 'never'],
      curly: ['error', 'all'],
      eqeqeq: ['error', 'always', { null: 'ignore' }],
      'max-lines-per-function': ['error', { max: 60, skipComments: true }],
      'max-depth': ['error', 3],
      'no-nested-ternary': 'error',
      'no-var': 'error',
      'prefer-const': 'error',
    },
  },
  {
    // Filled in by web/build.py
    files: ['web/demo/settings.js'],
    languageOptions: { globals: { __PRESET_TEMPLATES__: 'readonly' } },
  },
];
