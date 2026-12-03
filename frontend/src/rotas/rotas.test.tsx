import { screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { podeAcessar } from '@/lib/auth'
import { logadoComo, renderizarEm, simularApi, usuarioFalso } from '@/test/renderizar'

describe('rotas públicas', () => {
  it.each([
    ['/login', 'Acesse sua conta'],
    ['/rota-que-nao-existe', 'Página não encontrada'],
  ])('%s mostra o título certo dentro do layout base', async (url, titulo) => {
    simularApi()

    renderizarEm(url)

    expect(await screen.findByRole('heading', { level: 1, name: titulo })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Pular para o conteúdo' })).toBeInTheDocument()
    expect(screen.getByRole('main')).toBeInTheDocument()
  })
})

describe('rota protegida por papel', () => {
  it.each(['/cliente', '/operador', '/admin'])('sem sessão, %s vai para /login', async (url) => {
    logadoComo(null)

    const { router } = renderizarEm(url)

    expect(await screen.findByRole('heading', { name: 'Acesse sua conta' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/login')
  })

  it.each([
    ['cliente', '/cliente', 'Minha lavagem'],
    ['operador', '/operador', 'Operação'],
    ['admin', '/admin', 'Painel do administrador'],
  ] as const)('%s entra em %s', async (papel, url, titulo) => {
    logadoComo(usuarioFalso(papel))

    const { router } = renderizarEm(url)

    expect(await screen.findByRole('heading', { name: titulo })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe(url)
  })

  it('o admin entra no painel, que abre na aba Configurações', async () => {
    logadoComo(usuarioFalso('admin'))

    renderizarEm('/admin')

    expect(await screen.findByRole('heading', { name: 'Painel do administrador', level: 1 })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Configurações' })).toHaveAttribute('aria-selected', 'true')
  })

  it.each([
    ['cliente', '/admin', '/cliente', 'Minha lavagem'],
    ['cliente', '/operador', '/cliente', 'Minha lavagem'],
    ['operador', '/admin', '/operador', 'Operação'],
    ['operador', '/cliente', '/operador', 'Operação'],
    ['admin', '/cliente', '/admin', 'Painel do administrador'],
  ] as const)('%s em %s volta para %s', async (papel, url, destino, titulo) => {
    logadoComo(usuarioFalso(papel))

    const { router } = renderizarEm(url)

    expect(await screen.findByRole('heading', { name: titulo })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe(destino)
  })

  it('admin também abre a tela de operação', async () => {
    logadoComo(usuarioFalso('admin'))

    const { router } = renderizarEm('/operador')

    expect(await screen.findByRole('heading', { name: 'Operação' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/operador')
  })

  it('logado, /login leva para a tela do papel', async () => {
    logadoComo(usuarioFalso('operador'))

    const { router } = renderizarEm('/login')

    await waitFor(() => expect(router.state.location.pathname).toBe('/operador'))
  })

  it('podeAcessar: admin ⊇ operador, o resto só o próprio papel', () => {
    expect(podeAcessar('admin', ['operador'])).toBe(true)
    expect(podeAcessar('admin', ['cliente'])).toBe(false)
    expect(podeAcessar('operador', ['operador'])).toBe(true)
    expect(podeAcessar('operador', ['admin'])).toBe(false)
    expect(podeAcessar('cliente', ['operador'])).toBe(false)
  })
})

describe('página inicial', () => {
  it('mostra que a API está no ar', async () => {
    const fetchFalso = simularApi()

    renderizarEm('/')

    expect(await screen.findByText(/API no ar/)).toBeInTheDocument()
    expect(fetchFalso.mock.calls.map((c) => c[0])).toContain('/api/v1/health')
  })

  it('mostra o erro e o botão de tentar de novo quando a API cai', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))

    renderizarEm('/')

    expect(await screen.findByText(/API indisponível/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Tentar de novo' })).toBeInTheDocument()
  })
})
