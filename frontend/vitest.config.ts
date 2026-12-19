import { fileURLToPath } from 'node:url'
import { mergeConfig, defineConfig, configDefaults } from 'vitest/config'
import viteConfig from './vite.config.ts'

export default mergeConfig(
  viteConfig,
  defineConfig({
    test: {
      environment: 'jsdom',
      exclude: [...configDefaults.exclude, 'e2e/**'],
      root: fileURLToPath(new URL('./', import.meta.url)),
      // `yarn test:coverage`: the logic that copies the backend's has to be covered completely.
      coverage: {
        include: ['src/model/check.ts', 'src/model/check-text.ts'],
        thresholds: { 100: true },
      },
    },
  }),
)
