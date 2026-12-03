/**
 * Tempo real (seção 11): `EventSource` em /api/v1/eventos.
 *
 * - Os eventos atualizam o cache do TanStack Query direto (`setQueryData`), sem buscar a fila de
 *   novo: `estado` e `fila` trazem o mesmo corpo do GET /fila.
 * - O pedido do cliente e a agenda do dia vêm de GET /atendimentos: o evento `fila` só pede
 *   esses de novo quando eles podem ter mudado.
 * - `mensagem` e `mensagem_retirada` mantêm o chat (`CHAVES_TEMPO_REAL.mensagens`); a retirada
 *   fica no lugar dela, marcada (`retirada: true`, sem o texto nem o PIX).
 * - Aba voltou (`visibilitychange`): reconecta e recebe o estado completo.
 * - Conexão que morre calada (rede trocada, Wi-Fi caiu): a API manda `ping` a cada 20 s; com
 *   45 s sem nenhum evento, ou com o `offline` do navegador, mostra "Reconectando…" e reabre.
 * - Enquanto estiver desconectado, as consultas voltam a buscar a cada 30 s (`usePlanoB`).
 */

import { useEffect, useSyncExternalStore } from 'react'
import { useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { CHAVES, type FilaDaEquipe, type FilaDoCliente } from './agenda'
import { api } from './api'
import type { TipoPix } from './pix'

/** A chave usada no envio, normalizada: é o que o "Copiar chave PIX" copia. */
export type PixDaMensagem = { chave: string; tipo: TipoPix; nome: string }

export type MensagemDoBot = {
  id: number
  atendimento_id: number
  tipo: 'iniciou' | 'concluiu' | 'entrega'
  /** Null na retirada: a tela mostra "Esta mensagem foi cancelada pelo lava-jato." no lugar. */
  texto: string | null
  criado_em: string
  pix: PixDaMensagem | null
  /** A mensagem levou PIX (vale também na retirada, que não traz a chave). */
  com_pix: boolean
  /** O operador desfez a ação que gerou a mensagem. */
  retirada: boolean
}

type Estado = { fila: FilaDaEquipe | FilaDoCliente; mensagens?: MensagemDoBot[] }

export const CHAVES_TEMPO_REAL = {
  mensagens: ['mensagens'] as const,
}

/** Plano B: com o tempo real fora do ar, as telas buscam de novo a cada 30 s. */
export const PLANO_B_A_CADA = 30_000

/** Sem nenhum evento por mais que isso (o ping vem a cada 20 s), a conexão é dada como morta. */
export const SILENCIO_MAXIMO = 45_000
const CONFERIR_A_CADA = 5_000

// --- Estado da conexão (compartilhado entre as telas e as consultas) -----------------------

/** `desligado`: nenhuma tela de tempo real aberta. `conectando`: primeira tentativa. */
export type EstadoDaConexao = 'desligado' | 'conectando' | 'ao_vivo' | 'reconectando'

let estadoAtual: EstadoDaConexao = 'desligado'
const ouvintes = new Set<() => void>()

function definirEstado(novo: EstadoDaConexao) {
  if (novo === estadoAtual) return
  estadoAtual = novo
  for (const ouvinte of ouvintes) ouvinte()
}

function inscrever(ouvinte: () => void) {
  ouvintes.add(ouvinte)
  return () => ouvintes.delete(ouvinte)
}

export function useEstadoDaConexao(): EstadoDaConexao {
  return useSyncExternalStore(inscrever, () => estadoAtual)
}

/** O `refetchInterval` das consultas: nada com o SSE no ar; 30 s fora dele. */
export function usePlanoB(): number | false {
  return useEstadoDaConexao() === 'ao_vivo' ? false : PLANO_B_A_CADA
}

/**
 * O chat do bot (só o cliente). Com o SSE no ar, os eventos mantêm a lista; fora dele, busca
 * GET /mensagens a cada 30 s, como as outras consultas.
 */
export function useMensagens(ativo: boolean) {
  const planoB = usePlanoB()
  return useQuery({
    queryKey: CHAVES_TEMPO_REAL.mensagens,
    queryFn: async () => (await api.get<{ itens: MensagemDoBot[] }>('/mensagens')).itens,
    enabled: ativo,
    refetchInterval: planoB,
  })
}

// --- Aplicar os eventos no cache -----------------------------------------------------------

/**
 * O evento é mais novo que qualquer GET ainda em andamento: cancela a busca antes de gravar, senão
 * a resposta velha chegaria depois e apagaria o que o evento trouxe.
 */
function gravar<T>(queryClient: QueryClient, chave: readonly unknown[], dados: T | ((antes: T | undefined) => T)) {
  void queryClient.cancelQueries({ queryKey: chave, exact: true })
  queryClient.setQueryData<T>(chave, dados)
}

function aplicarFila(queryClient: QueryClient, nova: FilaDaEquipe | FilaDoCliente) {
  const anterior = queryClient.getQueryData<FilaDaEquipe | FilaDoCliente>(CHAVES.fila)
  gravar(queryClient, CHAVES.fila, nova)
  if (nova.visao === 'cliente') {
    const antes = anterior?.visao === 'cliente' ? anterior.meu : undefined
    const mudou =
      antes === undefined ||
      antes?.atendimento_id !== nova.meu?.atendimento_id ||
      antes?.status !== nova.meu?.status
    if (mudou) void queryClient.invalidateQueries({ queryKey: CHAVES.meus })
  } else {
    // A agenda do dia muda com agendamentos, check-ins e faltas, que a fila não mostra. Os números
    // de hoje (aba Ao vivo do admin) mudam com as entregas. Só as consultas na tela buscam de novo.
    void queryClient.invalidateQueries({ queryKey: ['atendimentos', 'dia'] })
    void queryClient.invalidateQueries({ queryKey: ['relatorios'] })
  }
}

function lerJson<T>(evento: Event): T | null {
  try {
    return JSON.parse((evento as MessageEvent<string>).data) as T
  } catch {
    return null
  }
}

/** Liga o tempo real enquanto a tela está montada. Sem `EventSource` (testes), fica no plano B. */
export function useTempoReal(habilitado = true) {
  const queryClient = useQueryClient()

  useEffect(() => {
    if (!habilitado || typeof EventSource === 'undefined') {
      definirEstado('reconectando')
      return () => definirEstado('desligado')
    }
    let fonte: EventSource | null = null
    let jaConectou = false
    let novaTentativa: ReturnType<typeof setTimeout> | undefined
    let ultimoSinal = Date.now()
    const sinal = () => {
      ultimoSinal = Date.now()
    }

    const conectar = () => {
      clearTimeout(novaTentativa)
      fonte?.close()
      sinal()
      // Reabrir ao voltar para a aba não mexe no indicador: só uma falha de verdade mostra
      // "Reconectando…" (sem piscar nem fazer o leitor de tela anunciar duas trocas à toa).
      if (!jaConectou) definirEstado('conectando')
      const atual = new EventSource('/api/v1/eventos', { withCredentials: true })
      fonte = atual

      atual.addEventListener('ping', sinal)
      atual.addEventListener('estado', (evento) => {
        sinal()
        const estado = lerJson<Estado>(evento)
        if (!estado) return
        jaConectou = true
        aplicarFila(queryClient, estado.fila)
        if (estado.mensagens) gravar(queryClient, CHAVES_TEMPO_REAL.mensagens, estado.mensagens)
        definirEstado('ao_vivo')
      })
      atual.addEventListener('fila', (evento) => {
        sinal()
        const fila = lerJson<FilaDaEquipe | FilaDoCliente>(evento)
        if (fila) aplicarFila(queryClient, fila)
      })
      atual.addEventListener('mensagem', (evento) => {
        sinal()
        const mensagem = lerJson<MensagemDoBot>(evento)
        if (!mensagem) return
        gravar<MensagemDoBot[]>(queryClient, CHAVES_TEMPO_REAL.mensagens, (lista = []) =>
          lista.some((m) => m.id === mensagem.id) ? lista : [...lista, mensagem],
        )
      })
      atual.addEventListener('mensagem_retirada', (evento) => {
        sinal()
        const retirada = lerJson<MensagemDoBot>(evento)
        if (!retirada) return
        // Fica no mesmo lugar da conversa, marcada como cancelada.
        gravar<MensagemDoBot[]>(queryClient, CHAVES_TEMPO_REAL.mensagens, (lista = []) =>
          lista.map((m) => (m.id === retirada.id ? { ...m, ...retirada, retirada: true, texto: null, pix: null } : m)),
        )
      })
      // O navegador tenta de novo sozinho (retry: 3000). Até o `estado` chegar, fica "Reconectando…".
      // Se o navegador desistir (ex.: resposta 401), tenta de novo no ritmo do plano B.
      atual.onerror = () => {
        if (fonte !== atual) return
        definirEstado('reconectando')
        if (atual.readyState === EventSource.CLOSED) novaTentativa = setTimeout(conectar, PLANO_B_A_CADA)
      }
    }

    const aoMudarVisibilidade = () => {
      if (document.visibilityState === 'visible') conectar()
    }
    const semRede = () => definirEstado('reconectando')
    const vigia = setInterval(() => {
      // Aba em segundo plano: o navegador atrasa os timers; quem decide é a volta para a aba.
      if (document.visibilityState === 'hidden' || Date.now() - ultimoSinal <= SILENCIO_MAXIMO) return
      definirEstado('reconectando')
      conectar()
    }, CONFERIR_A_CADA)

    conectar()
    document.addEventListener('visibilitychange', aoMudarVisibilidade)
    window.addEventListener('offline', semRede)
    window.addEventListener('online', conectar)
    return () => {
      document.removeEventListener('visibilitychange', aoMudarVisibilidade)
      window.removeEventListener('offline', semRede)
      window.removeEventListener('online', conectar)
      clearInterval(vigia)
      clearTimeout(novaTentativa)
      fonte?.close()
      fonte = null
      definirEstado('desligado')
    }
  }, [habilitado, queryClient])
}
