/** Regras do botão "Enviar pelo WhatsApp" (wa.me) no card do operador (seção 12). */

import type { Atendimento, AvisoWhatsApp, ModoDoWhatsApp } from './agenda'

/** O botão wa.me: só com celular E consentimento do cliente (seção 5.1), e com o texto pronto. */
export function linkDeReserva(atendimento: Atendimento, aviso: AvisoWhatsApp | null | undefined): string | null {
  if (!atendimento.celular || !atendimento.whatsapp_consentimento || !aviso?.texto) return null
  return `https://wa.me/${atendimento.celular.replace(/\D/g, '')}?text=${encodeURIComponent(aviso.texto)}`
}

/**
 * Quando o botão "Enviar pelo WhatsApp" aparece:
 * - modo console: sempre, depois do início e da conclusão (é o único jeito de o aviso chegar);
 * - Cloud API: só quando o envio falhou (ou foi ignorado por outro motivo que não o consentimento).
 * Nos dois casos, nunca sem consentimento e celular (`linkDeReserva`).
 */
export function mostrarReserva(modo: ModoDoWhatsApp, aviso: AvisoWhatsApp | null | undefined): boolean {
  if (modo === 'console') return true
  return aviso?.status === 'falhou' || aviso?.status === 'ignorada'
}
