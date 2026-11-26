import { screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { renderizarEm, respostaJson } from '@/test/renderizar'

describe('rotas', () => {
  it.each([
    ['/login', 'Acesse sua conta'],
    ['/cliente', 'Minha lavagem'],
    ['/operador', 'Operação'],
    ['/admin', 'Painel do dono'],
    ['/rota-que-nao-existe', 'Página não encontrada'],
  ])('%s mostra o título certo dentro do layout base', async (url, titulo) => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(respostaJson(200, { status: 'ok' })))

    renderizarEm(url)

    expect(await screen.findByRole('heading', { level: 1, name: titulo })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Pular para o conteúdo' })).toBeInTheDocument()
    expect(screen.getByRole('main')).toBeInTheDocument()
  })
})

describe('página inicial', () => {
  it('mostra que a API está no ar', async () => {
    const fetchFalso = vi.fn().mockResolvedValue(respostaJson(200, { status: 'ok' }))
    vi.stubGlobal('fetch', fetchFalso)

    renderizarEm('/')

    expect(await screen.findByText(/API no ar/)).toBeInTheDocument()
    expect(fetchFalso.mock.calls[0]?.[0]).toBe('/api/v1/health')
  })

  it('mostra o erro e o botão de tentar de novo quando a API cai', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))

    renderizarEm('/')

    expect(await screen.findByRole('alert')).toHaveTextContent('API indisponível')
    expect(screen.getByRole('button', { name: 'Tentar de novo' })).toBeInTheDocument()
  })
})
