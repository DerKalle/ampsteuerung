const js = require('@eslint/js');
const globals = require('globals');

module.exports = [
  { ignores: ['web/neu/**', 'node_modules/**'] },
  js.configs.recommended,
  {
    files: ['programm/ui/**/*.js', 'web/*.js'],
    languageOptions: { sourceType: 'script', globals: globals.browser },
    rules: {
      'one-var': ['error', 'never'],
      curly: ['error', 'all'],
      eqeqeq: ['error', 'always', { null: 'ignore' }],
      'prefer-const': 'error',
      'no-var': 'error',
    },
  },
  {
    files: ['web/feedback.js'],
    languageOptions: {
      globals: { SITE: 'readonly', $: 'readonly', E: 'readonly', merke: 'readonly', wo: 'readonly' },
    },
  },
  {
    files: ['web/demo.js'],
    languageOptions: { globals: { __NEU__: 'readonly' } },
  },
  {
    // Still violated by the code from before AGENTS.md. Remove entries as files are converted.
    files: ['programm/ui/console.js', 'programm/ui/setup.js', 'web/demo.js', 'web/feedback.js'],
    rules: {
      'no-empty': 'off',
      'no-undef': 'off',
      'no-unused-vars': 'off',
      'no-sparse-arrays': 'off',
      eqeqeq: 'off',
    },
  },
];
