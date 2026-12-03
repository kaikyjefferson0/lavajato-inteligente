/**
 * EventSource falso para os testes do tempo real: guarda as conexões abertas, e o teste manda os
 * eventos (`emitir`) ou derruba a conexão (`falhar`) quando quiser.
 */

import { act } from '@testing-library/react'
import { vi } from 'vitest'

export class FonteFalsa {
  static CONNECTING = 0
  static OPEN = 1
  static CLOSED = 2
  static abertas: FonteFalsa[] = []
  readyState = FonteFalsa.OPEN
  onerror: ((e: Event) => void) | null = null
  private ouvintes = new Map<string, ((e: MessageEvent<string>) => void)[]>()
  url: string
  opcoes?: EventSourceInit

  constructor(url: string, opcoes?: EventSourceInit) {
    this.url = url
    this.opcoes = opcoes
    FonteFalsa.abertas.push(this)
  }

  addEventListener(nome: string, ouvinte: (e: MessageEvent<string>) => void) {
    this.ouvintes.set(nome, [...(this.ouvintes.get(nome) ?? []), ouvinte])
  }

  close() {
    this.readyState = FonteFalsa.CLOSED
  }

  emitir(nome: string, dados: unknown) {
    const evento = new MessageEvent<string>(nome, { data: JSON.stringify(dados) })
    act(() => this.ouvintes.get(nome)?.forEach((ouvinte) => ouvinte(evento)))
  }

  falhar() {
    act(() => this.onerror?.(new Event('error')))
  }
}

/** Troca o EventSource do jsdom pelo falso (o setup desfaz depois de cada teste). */
export function instalarFonteFalsa() {
  FonteFalsa.abertas = []
  vi.stubGlobal('EventSource', FonteFalsa)
}

/** A conexão aberta mais recente. */
export function ultimaFonte(): FonteFalsa {
  const fonte = FonteFalsa.abertas.at(-1)
  if (!fonte) throw new Error('Nenhuma conexão de tempo real aberta')
  return fonte
}
