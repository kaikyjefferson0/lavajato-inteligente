import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { vi } from 'vitest'
import type { Usuario } from '@/lib/auth'
import { rotas } from '@/rotas/rotas'

/** Renderiza o app inteiro numa URL, com um QueryClient novo e sem novas tentativas. */
export function renderizarEm(url: string) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const router = createMemoryRouter(rotas, { initialEntries: [url] })
  const resultado = render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return { ...resultado, router, queryClient }
}

export function respostaJson(status: number, corpo: unknown): Response {
  return new Response(JSON.stringify(corpo), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

export const SEM_SESSAO = {
  erro: { codigo: 'nao_autenticado', mensagem: 'Entre na sua conta para continuar' },
}

/** Resposta de GET /sessoes/atual (sempre 200). */
export function sessaoDe(usuario: Usuario | null): Response {
  return respostaJson(200, { autenticado: usuario !== null, usuario })
}

export function usuarioFalso(papel: Usuario['papel'], extra: Partial<Usuario> = {}): Usuario {
  return {
    id: 1,
    nome: 'Ana Lima',
    email: 'ana@exemplo.com',
    celular: '+5581999999999',
    whatsapp_consentimento: true,
    papel,
    ativo: true,
    deve_trocar_senha: false,
    ...extra,
  }
}

type Rota = (init: RequestInit | undefined) => Response | Promise<Response>

/**
 * fetch falso por "MÉTODO /caminho" (sem o /api/v1). O que não estiver mapeado: /health ok,
 * /sessoes/atual sem sessão (200, autenticado: false) e /usuarios/eu sem sessão (401).
 */
export function simularApi(rotasFalsas: Record<string, Rota> = {}) {
  const fetchFalso = vi.fn(async (entrada: RequestInfo | URL, init?: RequestInit) => {
    const caminho = String(entrada).replace('/api/v1', '')
    const chave = `${init?.method ?? 'GET'} ${caminho}`
    const rota = rotasFalsas[chave]
    if (rota) return rota(init)
    if (chave === 'GET /health') return respostaJson(200, { status: 'ok' })
    if (chave === 'GET /sessoes/atual') return sessaoDe(null)
    if (chave === 'GET /usuarios/eu') return respostaJson(401, SEM_SESSAO)
    return respostaJson(404, { erro: { codigo: 'nao_encontrado', mensagem: 'Recurso não encontrado' } })
  })
  vi.stubGlobal('fetch', fetchFalso)
  return fetchFalso
}

export function logadoComo(usuario: Usuario | null, rotasFalsas: Record<string, Rota> = {}) {
  return simularApi({
    'GET /sessoes/atual': () => sessaoDe(usuario),
    ...rotasFalsas,
  })
}
