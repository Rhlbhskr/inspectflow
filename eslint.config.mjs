import tseslint from 'typescript-eslint'
export default tseslint.config({
  ignores: ['dist/**', 'node_modules/**', '.netlify/**', '.npm-cache/**', '.python-deps/**',
    '.venv/**', '.local-deps/**', '.ocr-models/**', 'workspace-data/**', 'outputs/**', 'test-results/**', 'playwright-report/**'],
}, ...tseslint.configs.recommended)
