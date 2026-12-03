import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { logadoComo, renderizarEm, respostaJson, sessaoDe, usuarioFalso } from '@/test/renderizar'

const DEMO = {
  ativo: true,
  contas: [
    { papel: 'admin', email: 'admin@demo.invalid' },
    { papel: 'operador', email: 'operador@demo.invalid' },
    { papel: 'cliente', email: 'cliente@demo.invalid' },
  ],
  senha: 'Vitrine2027demo',
}

describe('Aviso da demonstração no login', () => {
  it('fora da demonstração, o login não muda', async () => {
    logadoComo(null, { 'GET /demo': () => respostaJson(200, { ativo: false, contas: [], senha: null }) })
    renderizarEm('/login')

    expect(await screen.findByRole('button', { name: 'Entrar' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Ambiente de demonstração' })).not.toBeInTheDocument()
  })

  it('se a API não responder o /demo, o login segue sem o aviso', async () => {
    logadoComo(null)
    renderizarEm('/login')

    expect(await screen.findByRole('button', { name: 'Entrar' })).toBeInTheDocument()
    expect(screen.queryByText(/demonstração/)).not.toBeInTheDocument()
  })

  it('mostra o aviso, os três acessos e a senha', async () => {
    logadoComo(null, { 'GET /demo': () => respostaJson(200, DEMO) })
    renderizarEm('/login')

    const titulo = await screen.findByRole('heading', { name: 'Ambiente de demonstração' })
    const aviso = titulo.closest('section')!
    expect(aviso).toHaveTextContent('Os dados são fictícios e reiniciam todo dia.')
    const botoes = within(aviso).getAllByRole('button')
    expect(botoes.map((b) => b.textContent)).toEqual([
      'Entrar como Administradoradmin@demo.invalid',
      'Entrar como Operadoroperador@demo.invalid',
      'Entrar como Clientecliente@demo.invalid',
    ])
    expect(aviso).toHaveTextContent('Senha das três contas: Vitrine2027demo')
    expect(aviso).toHaveTextContent('Para testar do zero, crie sua conta na aba Criar conta.')
  })

  it('o link "Criar conta" do aviso abre a aba do cadastro', async () => {
    logadoComo(null, { 'GET /demo': () => respostaJson(200, DEMO) })
    const usuario = userEvent.setup()
    const { router } = renderizarEm('/login')

    const titulo = await screen.findByRole('heading', { name: 'Ambiente de demonstração' })
    await usuario.click(within(titulo.closest('section')!).getByRole('link', { name: 'Criar conta' }))

    expect(router.state.location.search).toBe('?aba=criar')
    expect(screen.getByRole('tab', { name: 'Criar conta' })).toHaveAttribute('aria-selected', 'true')
  })

  it('um toque entra na conta escolhida e vai para a tela do papel', async () => {
    let logado = false
    let corpo: unknown = null
    logadoComo(null, {
      'GET /demo': () => respostaJson(200, DEMO),
      'POST /sessoes': (init) => {
        logado = true
        corpo = JSON.parse(String(init?.body))
        return respostaJson(201, {
          usuario: { id: 2, nome: 'Carlos Mendes', papel: 'operador', deve_trocar_senha: false },
          destino: '/operador',
        })
      },
      'GET /sessoes/atual': () =>
        sessaoDe(logado ? usuarioFalso('operador', { nome: 'Carlos Mendes' }) : null),
    })
    const usuario = userEvent.setup()
    const { router } = renderizarEm('/login')

    await usuario.click(await screen.findByRole('button', { name: /Entrar como Operador/ }))

    expect(await screen.findByRole('heading', { name: 'Operação' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/operador')
    expect(corpo).toEqual({ email: 'operador@demo.invalid', senha: 'Vitrine2027demo' })
  })

  it('mostra o erro da API se a conta não entrar', async () => {
    logadoComo(null, {
      'GET /demo': () => respostaJson(200, DEMO),
      'POST /sessoes': () =>
        respostaJson(401, { erro: { codigo: 'credenciais_invalidas', mensagem: 'E-mail ou senha incorretos' } }),
    })
    const usuario = userEvent.setup()
    renderizarEm('/login')

    await usuario.click(await screen.findByRole('button', { name: /Entrar como Cliente/ }))

    expect(await screen.findByRole('alert')).toHaveTextContent('E-mail ou senha incorretos')
  })
})
