import { QueryClient } from '@tanstack/react-query'
import { ErroApi } from './api'

/** Erros 4xx são definitivos (sessão, permissão, dados): não adianta tentar de novo. */
export function deveTentarDeNovo(tentativas: number, erro: unknown): boolean {
  if (erro instanceof ErroApi && erro.status >= 400 && erro.status < 500) return false
  return tentativas < 2
}

export function criarQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: deveTentarDeNovo, staleTime: 15_000, refetchOnWindowFocus: true },
      mutations: { retry: false },
    },
  })
}
