import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { logadoComo, renderizarEm, respostaJson, usuarioFalso } from '@/test/renderizar'

function corpoDe(init: RequestInit | undefined): unknown {
  return JSON.parse(String(init?.body))
}

describe('Entrar', () => {
  it('valida no campo e foca o primeiro erro, sem chamar a API', async () => {
    const fetchFalso = logadoComo(null)
    const usuario = userEvent.setup()
    renderizarEm('/login')

    await usuario.click(await screen.findByRole('button', { name: 'Entrar' }))

    const email = screen.getByLabelText('E-mail')
    expect(email).toHaveFocus()
    expect(email).toHaveAttribute('aria-invalid', 'true')
    expect(email).toHaveAccessibleDescription('Informe o e-mail')
    expect(screen.getByText('Informe a senha')).toBeInTheDocument()
    expect(fetchFalso.mock.calls.some((c) => String(c[0]).endsWith('/sessoes'))).toBe(false)
  })

  it('entra e vai para o destino que a API devolveu', async () => {
    let logado = false
    const fetchFalso = logadoComo(null, {
      'POST /sessoes': () => {
        logado = true
        return respostaJson(201, {
          usuario: { id: 7, nome: 'Davi', papel: 'operador' },
          destino: '/operador',
        })
      },
      'GET /usuarios/eu': () =>
        logado
          ? respostaJson(200, usuarioFalso('operador', { nome: 'Davi' }))
          : respostaJson(401, { erro: { codigo: 'nao_autenticado', mensagem: 'x' } }),
    })
    const usuario = userEvent.setup()
    const { router } = renderizarEm('/login')

    await usuario.type(await screen.findByLabelText('E-mail'), ' davi@lavajato.com ')
    await usuario.type(screen.getByLabelText('Senha'), 'senha123')
    await usuario.click(screen.getByRole('button', { name: 'Entrar' }))

    expect(await screen.findByRole('heading', { name: 'Operação' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/operador')
    expect(screen.getByText('Davi')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sair' })).toBeInTheDocument()
    const login = fetchFalso.mock.calls.find((c) => String(c[0]).endsWith('/sessoes'))
    expect(corpoDe(login?.[1])).toEqual({ email: 'davi@lavajato.com', senha: 'senha123' })
    expect((login?.[1]?.headers as Record<string, string>)['Content-Type']).toBe('application/json')
  })

  it('mostra o erro da API perto do botão e o botão "Entrando…" durante o envio', async () => {
    let responder: (r: Response) => void = () => {}
    logadoComo(null, {
      'POST /sessoes': () =>
        new Promise<Response>((resolve) => {
          responder = resolve
        }),
    })
    const usuario = userEvent.setup()
    renderizarEm('/login')

    await usuario.type(await screen.findByLabelText('E-mail'), 'ana@exemplo.com')
    await usuario.type(screen.getByLabelText('Senha'), 'errada123')
    await usuario.click(screen.getByRole('button', { name: 'Entrar' }))

    expect(await screen.findByRole('button', { name: 'Entrando…' })).toBeDisabled()
    responder(
      respostaJson(401, {
        erro: { codigo: 'credenciais_invalidas', mensagem: 'E-mail ou senha incorretos' },
      }),
    )
    expect(await screen.findByRole('alert')).toHaveTextContent('E-mail ou senha incorretos')
    expect(screen.getByRole('button', { name: 'Entrar' })).toBeEnabled()
  })

  it('mostra e oculta a senha', async () => {
    logadoComo(null)
    const usuario = userEvent.setup()
    renderizarEm('/login')

    const senha = await screen.findByLabelText('Senha')
    const botao = screen.getByRole('button', { name: 'Mostrar senha' })
    expect(senha).toHaveAttribute('type', 'password')
    expect(senha).toHaveAttribute('autocomplete', 'current-password')

    await usuario.click(botao)
    expect(senha).toHaveAttribute('type', 'text')
    expect(botao).toHaveAttribute('aria-pressed', 'true')

    await usuario.click(botao)
    expect(senha).toHaveAttribute('type', 'password')
  })
})

describe('Criar conta', () => {
  async function abrirAba() {
    const usuario = userEvent.setup()
    const resultado = renderizarEm('/login')
    await usuario.click(await screen.findByRole('tab', { name: 'Criar conta' }))
    return { usuario, ...resultado }
  }

  it('aplica a máscara no celular e deixa o WhatsApp marcado', async () => {
    logadoComo(null)
    const { usuario } = await abrirAba()

    const celular = screen.getByLabelText('Celular com DDD')
    await usuario.type(celular, '81999998888')

    expect(celular).toHaveValue('(81) 99999-8888')
    expect(
      screen.getByRole('checkbox', { name: 'Quero receber avisos da minha lavagem pelo WhatsApp' }),
    ).toBeChecked()
  })

  it('valida ao sair do campo e mostra a regra de senha', async () => {
    logadoComo(null)
    const { usuario } = await abrirAba()

    await usuario.type(screen.getByLabelText('Celular com DDD'), '8133334444')
    await usuario.type(screen.getByLabelText('Senha'), 'abcdefgh')
    await usuario.tab()

    expect(screen.getByLabelText('Celular com DDD')).toHaveAccessibleDescription(
      'Informe um celular válido com DDD',
    )
    expect(screen.getByLabelText('Senha')).toHaveAccessibleDescription(
      'A senha precisa ter pelo menos uma letra e um número',
    )
    expect(screen.queryByText('Mínimo de 8 caracteres, com letra e número.')).not.toBeInTheDocument()
  })

  it('cria a conta com o celular só em dígitos e vai para /cliente', async () => {
    let logado = false
    const fetchFalso = logadoComo(null, {
      'POST /usuarios': () => {
        logado = true
        return respostaJson(201, {
          usuario: { id: 3, nome: 'Carla', papel: 'cliente' },
          destino: '/cliente',
        })
      },
      'GET /usuarios/eu': () =>
        logado
          ? respostaJson(200, usuarioFalso('cliente', { nome: 'Carla' }))
          : respostaJson(401, { erro: { codigo: 'nao_autenticado', mensagem: 'x' } }),
    })
    const { usuario, router } = await abrirAba()

    await usuario.type(screen.getByLabelText('Nome'), 'Carla')
    await usuario.type(screen.getByLabelText('E-mail'), 'carla@exemplo.com')
    await usuario.type(screen.getByLabelText('Celular com DDD'), '81988887777')
    await usuario.type(screen.getByLabelText('Senha'), 'lavagem2026')
    await usuario.click(screen.getByRole('checkbox'))
    await usuario.click(screen.getByRole('button', { name: 'Criar conta' }))

    expect(await screen.findByRole('heading', { name: 'Minha lavagem' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/cliente')
    const cadastro = fetchFalso.mock.calls.find((c) => String(c[0]).endsWith('/usuarios'))
    expect(corpoDe(cadastro?.[1])).toEqual({
      nome: 'Carla',
      email: 'carla@exemplo.com',
      celular: '81988887777',
      senha: 'lavagem2026',
      whatsapp_consentimento: false,
    })
  })

  it('e-mail já cadastrado aparece no próprio campo', async () => {
    logadoComo(null, {
      'POST /usuarios': () =>
        respostaJson(409, {
          erro: { codigo: 'email_em_uso', mensagem: 'Já existe uma conta com esse e-mail' },
        }),
    })
    const { usuario } = await abrirAba()

    await usuario.type(screen.getByLabelText('Nome'), 'Carla')
    await usuario.type(screen.getByLabelText('E-mail'), 'carla@exemplo.com')
    await usuario.type(screen.getByLabelText('Celular com DDD'), '81988887777')
    await usuario.type(screen.getByLabelText('Senha'), 'lavagem2026')
    await usuario.click(screen.getByRole('button', { name: 'Criar conta' }))

    const email = screen.getByLabelText('E-mail')
    await waitFor(() =>
      expect(email).toHaveAccessibleDescription('Já existe uma conta com esse e-mail'),
    )
    expect(email).toHaveFocus()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})

describe('blur seguido de envio', () => {
  it('tocar em Criar conta saindo de um campo inválido envia e mostra todos os erros', async () => {
    logadoComo(null)
    const usuario = userEvent.setup()
    renderizarEm('/login')
    await usuario.click(await screen.findByRole('tab', { name: 'Criar conta' }))

    await usuario.type(screen.getByLabelText('Senha'), 'abcdefgh')
    // O foco ainda está na senha: o clique dispara pointerdown → blur → submit.
    await usuario.click(screen.getByRole('button', { name: 'Criar conta' }))

    expect(screen.getByLabelText('Nome')).toHaveFocus()
    expect(screen.getByLabelText('Nome')).toHaveAccessibleDescription('Informe o nome')
    expect(screen.getByLabelText('E-mail')).toHaveAccessibleDescription('Informe o e-mail')
    expect(screen.getByLabelText('Celular com DDD')).toHaveAccessibleDescription(
      'Informe o celular',
    )
  })
})

describe('Sair', () => {
  it('apaga a sessão e volta para /login', async () => {
    let logado = true
    const fetchFalso = logadoComo(null, {
      'GET /usuarios/eu': () =>
        logado
          ? respostaJson(200, usuarioFalso('cliente'))
          : respostaJson(401, { erro: { codigo: 'nao_autenticado', mensagem: 'x' } }),
      'DELETE /sessoes/atual': () => {
        logado = false
        return new Response(null, { status: 204 })
      },
    })
    const usuario = userEvent.setup()
    const { router } = renderizarEm('/cliente')

    await usuario.click(await screen.findByRole('button', { name: 'Sair' }))

    expect(await screen.findByRole('heading', { name: 'Acesse sua conta' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/login')
    expect(fetchFalso.mock.calls.some((c) => c[1]?.method === 'DELETE')).toBe(true)
  })
})
