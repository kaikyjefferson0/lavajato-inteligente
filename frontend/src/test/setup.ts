import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { toast } from 'sonner'
import { afterEach, vi } from 'vitest'

// O jsdom não tem ResizeObserver; o Checkbox do Radix usa para medir o controle.
if (!('ResizeObserver' in globalThis)) {
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
}

afterEach(() => {
  // O sonner guarda os toasts no módulo: sem isso, o toast de um teste aparece no seguinte.
  toast.dismiss()
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})
