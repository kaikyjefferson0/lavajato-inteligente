/**
 * Página pública de acompanhamento (/acompanhar/:token): GET /acompanhar/{token} e o SSE do token.
 *
 * - Sem login: a posse do link é a autorização. A API devolve só o necessário (primeiro nome,
 *   carro, lavagem, status, posição, previsão e horários) e o mesmo 404 para link inválido ou
 *   expirado (24 h depois da entrega).
 * - O SSE (/acompanhar/{token}/eventos) manda `event: acompanhamento` com o mesmo corpo do GET a
 *   cada mudança na fila; o evento grava direto no cache.
 * - A conexão é desta página (não a das telas logadas): o estado vai para o `AoVivo` por prop.
 *   Caiu: "Reconectando…", o navegador tenta de novo sozinho (retry: 3000) e, enquanto isso, o GET
 *   volta a buscar a cada 30 s. Fechada de vez (link expirou com a página aberta), busca o GET, que
 *   responde 404 e troca a tela pelo aviso de link expirado.
 */

import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ErroApi } from './api'
import type { StatusAtendimento } from './agenda'
import { PLANO_B_A_CADA, SILENCIO_MAXIMO, type EstadoDaConexao } from './tempo-real'

export type Acompanhamento = {
  primeiro_nome: string
  /** "Onix (ABC1D23)" */
  veiculo: string
  tipo_lavagem: string
  status: StatusAtendimento
  /** Só na fila: 1 = o próximo a lavar. */
  posicao: number | null
  previsao_ativa: boolean
  /** ISO UTC; só com a previsão ligada, na fila ou lavando. */
  previsto: string | null
  minutos_restantes: number | null
  atrasado: boolean | null
  chegada_em: string | null
  iniciado_em: string | null
  concluido_em: string | null
}

export const chaveDoAcompanhamento = (token: string) => ['acompanhar', token] as const

/** 404 (link inválido ou expirado) e 429 (limite) não melhoram tentando de novo na hora. */
export function semVolta(erro: unknown): boolean {
  return erro instanceof ErroApi && (erro.status === 404 || erro.status === 429)
}

export function useAcompanhamento(token: string) {
  const queryClient = useQueryClient()
  const [conexao, setConexao] = useState<EstadoDaConexao>('conectando')
  const consulta = useQuery({
    queryKey: chaveDoAcompanhamento(token),
    queryFn: () => api.get<Acompanhamento>(`/acompanhar/${encodeURIComponent(token)}`),
    retry: (tentativas, erro) => !semVolta(erro) && tentativas < 2,
    refetchInterval: (query) => (conexao === 'ao_vivo' || semVolta(query.state.error) ? false : PLANO_B_A_CADA),
  })
  // O SSE só abre depois que o link provou que existe (um link errado não fica tentando conectar).
  const valido = consulta.isSuccess

  useEffect(() => {
    if (!valido || typeof EventSource === 'undefined') return
    let fonte: EventSource | null = null
    let novaTentativa: ReturnType<typeof setTimeout> | undefined
    let ultimoSinal = Date.now()
    const chave = chaveDoAcompanhamento(token)

    const conectar = () => {
      clearTimeout(novaTentativa)
      fonte?.close()
      ultimoSinal = Date.now()
      const atual = new EventSource(`/api/v1/acompanhar/${encodeURIComponent(token)}/eventos`)
      fonte = atual
      atual.addEventListener('ping', () => {
        ultimoSinal = Date.now()
      })
      atual.addEventListener('acompanhamento', (evento) => {
        ultimoSinal = Date.now()
        try {
          const dados = JSON.parse((evento as MessageEvent<string>).data) as Acompanhamento
          void queryClient.cancelQueries({ queryKey: chave, exact: true })
          queryClient.setQueryData(chave, dados)
          setConexao('ao_vivo')
        } catch {
          // evento malformado: o próximo traz o estado inteiro de novo
        }
      })
      atual.onerror = () => {
        if (fonte !== atual) return
        setConexao('reconectando')
        if (atual.readyState === EventSource.CLOSED) {
          // Fechada de vez: o GET diz se o link expirou (404) ou se foi só a rede.
          void queryClient.invalidateQueries({ queryKey: chave, exact: true })
          novaTentativa = setTimeout(conectar, PLANO_B_A_CADA)
        }
      }
    }

    const aoVoltar = () => {
      if (document.visibilityState === 'visible') conectar()
    }
    const vigia = setInterval(() => {
      if (document.visibilityState === 'hidden' || Date.now() - ultimoSinal <= SILENCIO_MAXIMO) return
      setConexao('reconectando')
      conectar()
    }, 5_000)
    const semRede = () => setConexao('reconectando')

    conectar()
    document.addEventListener('visibilitychange', aoVoltar)
    window.addEventListener('offline', semRede)
    window.addEventListener('online', conectar)
    return () => {
      document.removeEventListener('visibilitychange', aoVoltar)
      window.removeEventListener('offline', semRede)
      window.removeEventListener('online', conectar)
      clearInterval(vigia)
      clearTimeout(novaTentativa)
      fonte?.close()
      fonte = null
    }
  }, [valido, token, queryClient])

  // Sem EventSource (testes, navegador antigo) a página segue pelo GET a cada 30 s.
  const semTempoReal = typeof EventSource === 'undefined'
  return { consulta, conexao: semTempoReal ? ('reconectando' as const) : conexao }
}
