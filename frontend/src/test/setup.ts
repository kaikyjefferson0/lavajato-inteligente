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

// O jsdom não tem pointer capture; o toast do sonner usa ao tocar nele (ex.: no botão "Desfazer").
const prototipo: Partial<Pick<Element, 'setPointerCapture' | 'releasePointerCapture' | 'hasPointerCapture'>> =
  Element.prototype
if (!prototipo.setPointerCapture) {
  prototipo.setPointerCapture = () => {}
  prototipo.releasePointerCapture = () => {}
  prototipo.hasPointerCapture = () => false
}

// O jsdom não rola elementos; o Select do Radix chama scrollIntoView no item escolhido ao abrir.
if (!Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = () => {}
}

afterEach(() => {
  // O sonner guarda os toasts no módulo: sem isso, o toast de um teste aparece no seguinte.
  toast.dismiss()
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})
