import { useQuery } from '@tanstack/react-query'
import { api } from './api'
import type { Usuario } from './auth'

export type ContaPublica = { papel: Usuario['papel']; email: string }

/** GET /demo (público): a instância publicada é a demonstração? Quais são os acessos? */
export type Demonstracao = { ativo: boolean; contas: ContaPublica[]; senha: string | null }

export function useDemonstracao() {
  return useQuery({
    queryKey: ['demo'],
    queryFn: ({ signal }) => api.get<Demonstracao>('/demo', { sinal: signal }),
    // Não muda enquanto a API está no ar; se falhar, o login segue sem o aviso.
    staleTime: Infinity,
    retry: false,
  })
}
