import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, renderHook, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AoVivo } from '@/components/estado/AoVivo'
import type { FilaDaEquipe, FilaDoCliente } from './agenda'
import { CHAVES } from './agenda'
import { FonteFalsa } from '@/test/fonteFalsa'
import { CHAVES_TEMPO_REAL, useEstadoDaConexao, usePlanoB, useTempoReal, type MensagemDoBot } from './tempo-real'

const ultima = () => FonteFalsa.abertas.at(-1)!

const FILA_DO_CLIENTE: FilaDoCliente = {
  visao: 'cliente',
  meu: { atendimento_id: 7, status: 'aguardando', posicao: 2, previsto: null, minutos_restantes: null, atrasado: null },
  previsao_ativa: false,
}

const MENSAGEM: MensagemDoBot = {
  id: 1,
  atendimento_id: 7,
  tipo: 'iniciou',
  texto: 'Olá! A lavagem começou.',
  criado_em: '2027-03-10T12:00:00+00:00',
  pix: null,
  com_pix: false,
  retirada: false,
}

function montar() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const fetchFalso = vi.fn()
  vi.stubGlobal('fetch', fetchFalso)
  const embrulho = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
  const hook = renderHook(
    () => {
      useTempoReal()
      return { estado: useEstadoDaConexao(), planoB: usePlanoB() }
    },
    { wrapper: embrulho },
  )
  return { queryClient, fetchFalso, hook }
}

describe('useTempoReal', () => {
  beforeEach(() => {
    FonteFalsa.abertas = []
    vi.stubGlobal('EventSource', FonteFalsa)
  })
  afterEach(() => vi.unstubAllGlobals())

  it('conecta em /api/v1/eventos com o cookie e fica ao vivo quando o estado chega', () => {
    const { hook } = montar()

    expect(ultima().url).toBe('/api/v1/eventos')
    expect(ultima().opcoes).toEqual({ withCredentials: true })
    expect(hook.result.current.estado).toBe('conectando')
    expect(hook.result.current.planoB).toBe(30_000)

    ultima().emitir('estado', { fila: FILA_DO_CLIENTE, mensagens: [MENSAGEM] })

    expect(hook.result.current).toEqual({ estado: 'ao_vivo', planoB: false })
  })

  it('atualiza o cache com os eventos, sem buscar a fila de novo', () => {
    const { queryClient, fetchFalso } = montar()
    ultima().emitir('estado', { fila: FILA_DO_CLIENTE, mensagens: [] })

    const nova = { ...FILA_DO_CLIENTE, meu: { ...FILA_DO_CLIENTE.meu!, posicao: 1 } }
    ultima().emitir('fila', nova)

    expect(queryClient.getQueryData(CHAVES.fila)).toEqual(nova)
    expect(fetchFalso).not.toHaveBeenCalled()
  })

  it('a fila da equipe vai direto para o cache', () => {
    const { queryClient } = montar()
    const equipe: FilaDaEquipe = {
      visao: 'equipe',
      ordem: [],
      em_lavagem: [],
      concluidos: [],
      vagas: 2,
      prioridade_n: 2,
      previsao_ativa: false,
    }

    ultima().emitir('estado', { fila: equipe })

    expect(queryClient.getQueryData(CHAVES.fila)).toEqual(equipe)
  })

  it('mensagem nova entra no chat e a retirada fica no lugar, marcada e sem o texto', () => {
    const { queryClient } = montar()
    ultima().emitir('estado', { fila: FILA_DO_CLIENTE, mensagens: [] })

    ultima().emitir('mensagem', MENSAGEM)
    ultima().emitir('mensagem', MENSAGEM) // repetida (reconexão): não duplica
    expect(queryClient.getQueryData(CHAVES_TEMPO_REAL.mensagens)).toEqual([MENSAGEM])

    ultima().emitir('mensagem_retirada', { ...MENSAGEM, texto: null, retirada: true })
    expect(queryClient.getQueryData(CHAVES_TEMPO_REAL.mensagens)).toEqual([
      { ...MENSAGEM, texto: null, pix: null, retirada: true },
    ])
  })

  it('caiu: fica "reconectando" e volta ao plano B de 30 s', () => {
    const { hook } = montar()
    ultima().emitir('estado', { fila: FILA_DO_CLIENTE })

    ultima().falhar()

    expect(hook.result.current).toEqual({ estado: 'reconectando', planoB: 30_000 })
  })

  it('ao voltar para a aba, reconecta e recebe o estado completo, sem piscar o indicador', () => {
    const { hook } = montar()
    const primeira = ultima()
    primeira.emitir('estado', { fila: FILA_DO_CLIENTE })

    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
    act(() => document.dispatchEvent(new Event('visibilitychange')))

    expect(primeira.readyState).toBe(FonteFalsa.CLOSED)
    expect(FonteFalsa.abertas).toHaveLength(2)
    expect(hook.result.current.estado).toBe('ao_vivo')
  })

  it('conexão que morreu calada: 45 s sem nenhum evento mostra "Reconectando…" e reabre', () => {
    vi.useFakeTimers()
    try {
      const { hook } = montar()
      const primeira = ultima()
      primeira.emitir('estado', { fila: FILA_DO_CLIENTE })

      // O ping a cada 20 s mantém "Ao vivo".
      act(() => vi.advanceTimersByTime(20_000))
      primeira.emitir('ping', {})
      act(() => vi.advanceTimersByTime(40_000))
      expect(hook.result.current.estado).toBe('ao_vivo')
      expect(FonteFalsa.abertas).toHaveLength(1)

      // Depois, silêncio.
      act(() => vi.advanceTimersByTime(10_000))
      expect(hook.result.current).toEqual({ estado: 'reconectando', planoB: 30_000 })
      expect(primeira.readyState).toBe(FonteFalsa.CLOSED)
      expect(FonteFalsa.abertas).toHaveLength(2)
    } finally {
      vi.useRealTimers()
    }
  })

  it('o navegador ficou sem rede: "Reconectando…" na hora, e reabre quando a rede volta', () => {
    const { hook } = montar()
    ultima().emitir('estado', { fila: FILA_DO_CLIENTE })

    act(() => window.dispatchEvent(new Event('offline')))
    expect(hook.result.current.estado).toBe('reconectando')

    act(() => window.dispatchEvent(new Event('online')))
    expect(FonteFalsa.abertas).toHaveLength(2)
    ultima().emitir('estado', { fila: FILA_DO_CLIENTE })
    expect(hook.result.current.estado).toBe('ao_vivo')
  })

  it('fecha a conexão ao sair da tela', () => {
    const { hook } = montar()

    hook.unmount()

    expect(ultima().readyState).toBe(FonteFalsa.CLOSED)
  })
})

describe('AoVivo', () => {
  beforeEach(() => {
    FonteFalsa.abertas = []
    vi.stubGlobal('EventSource', FonteFalsa)
  })

  function Tela() {
    useTempoReal()
    return <AoVivo />
  }

  it('mostra "Ao vivo" e depois "Reconectando…" numa região de status', () => {
    const queryClient = new QueryClient()
    render(
      <QueryClientProvider client={queryClient}>
        <Tela />
      </QueryClientProvider>,
    )
    expect(screen.getByRole('status')).toHaveTextContent('')

    ultima().emitir('estado', { fila: FILA_DO_CLIENTE })
    expect(screen.getByRole('status')).toHaveTextContent('Ao vivo')

    ultima().falhar()
    expect(screen.getByRole('status')).toHaveTextContent('Reconectando…')
  })
})
