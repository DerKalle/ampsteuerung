const js = require('@eslint/js');
const globals = require('globals');

module.exports = [
  { ignores: ['web/neu/**', 'node_modules/**'] },
  js.configs.recommended,
  {
    files: ['programm/ui/**/*.js', 'web/*.js'],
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
    // Still violated by the code from before AGENTS.md. Remove entries as files are converted.
    files: ['programm/ui/setup.js', 'web/demo.js'],
    languageOptions: { sourceType: 'script', globals: { __NEU__: 'readonly' } },
    rules: {
      'max-lines-per-function': 'off',
      'max-depth': 'off',
      'no-nested-ternary': 'off',
      'no-empty': 'off',
      'no-undef': 'off',
      'no-unused-vars': 'off',
      'no-sparse-arrays': 'off',
      eqeqeq: 'off',
    },
  },
];
