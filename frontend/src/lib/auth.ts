/**
 * Sessão do usuário no front. A fonte da verdade é GET /usuarios/eu (TanStack Query):
 * 401 vira `null` (ninguém logado), não erro. O cookie é HttpOnly: o front nunca vê o token.
 */

import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { api, ErroApi } from './api'

export type Papel = 'cliente' | 'operador' | 'admin'

export type Usuario = {
  id: number
  nome: string
  email: string
  celular: string | null
  whatsapp_consentimento: boolean
  papel: Papel
  ativo: boolean
}

export type SessaoAberta = {
  usuario: { id: number; nome: string; papel: Papel }
  destino: string
}

export type DadosLogin = { email: string; senha: string }

export type DadosCadastro = {
  nome: string
  email: string
  celular: string
  senha: string
  whatsapp_consentimento: boolean
}

export const CHAVE_USUARIO = ['usuarios', 'eu'] as const

export const DESTINO_POR_PAPEL: Record<Papel, string> = {
  cliente: '/cliente',
  operador: '/operador',
  admin: '/admin',
}

/**
 * O admin também entra nas telas de operador (admin ⊇ operador), como na API.
 * A tela do cliente é só do cliente: o admin não tem pedido próprio.
 */
export function podeAcessar(papel: Papel, permitidos: readonly Papel[]): boolean {
  if (permitidos.includes(papel)) return true
  return papel === 'admin' && permitidos.includes('operador')
}

export async function buscarUsuarioAtual(): Promise<Usuario | null> {
  try {
    return await api.get<Usuario>('/usuarios/eu')
  } catch (erro) {
    if (erro instanceof ErroApi && erro.status === 401) return null
    throw erro
  }
}

export function useUsuarioAtual() {
  return useQuery({ queryKey: CHAVE_USUARIO, queryFn: buscarUsuarioAtual })
}

/** Depois de abrir a sessão, carrega o usuário antes de navegar (a rota protegida já o encontra). */
async function carregarUsuario(queryClient: QueryClient): Promise<void> {
  await queryClient.fetchQuery({ queryKey: CHAVE_USUARIO, queryFn: buscarUsuarioAtual, staleTime: 0 })
}

export function useEntrar() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (dados: DadosLogin) => {
      const sessao = await api.post<SessaoAberta>('/sessoes', dados)
      await carregarUsuario(queryClient)
      return sessao
    },
  })
}

export function useCriarConta() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (dados: DadosCadastro) => {
      const sessao = await api.post<SessaoAberta>('/usuarios', dados)
      await carregarUsuario(queryClient)
      return sessao
    },
  })
}

export function useSair() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => api.delete('/sessoes/atual'),
    onSettled: () => {
      // Mesmo se a sessão já tinha caído (401), o front esquece o usuário e os dados dele.
      queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== CHAVE_USUARIO[0] })
      queryClient.setQueryData(CHAVE_USUARIO, null)
    },
  })
}

/** Erros de campo do 422 ({"campo": "body.email"}) por nome de campo. */
export function errosDeCampo(erro: unknown): Record<string, string> {
  if (!(erro instanceof ErroApi) || !Array.isArray(erro.detalhes)) return {}
  const porCampo: Record<string, string> = {}
  for (const item of erro.detalhes as { campo?: unknown; mensagem?: unknown }[]) {
    if (typeof item.campo !== 'string' || typeof item.mensagem !== 'string') continue
    const campo = item.campo.split('.').at(-1)
    if (campo && !porCampo[campo]) porCampo[campo] = item.mensagem
  }
  return porCampo
}
