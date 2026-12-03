import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { logadoComo, renderizarEm, respostaJson, sessaoDe, usuarioFalso } from '@/test/renderizar'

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
          usuario: { id: 7, nome: 'Davi', papel: 'operador', deve_trocar_senha: false },
          destino: '/operador',
        })
      },
      'GET /sessoes/atual': () => sessaoDe(logado ? usuarioFalso('operador', { nome: 'Davi' }) : null),
    })
    const usuario = userEvent.setup()
    const { router } = renderizarEm('/login')

    await usuario.type(await screen.findByLabelText('E-mail'), ' davi@lavajato.com ')
    await usuario.type(screen.getByLabelText('Senha'), 'senha123')
    await usuario.click(screen.getByRole('button', { name: 'Entrar' }))

    expect(await screen.findByRole('heading', { name: 'Operação' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/operador')
    expect(screen.getByRole('button', { name: 'Davi Operador' })).toBeInTheDocument()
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

    // aria-disabled (não disabled): o botão continua focável e o foco não cai no <body>.
    const enviando = await screen.findByRole('button', { name: 'Entrando…' })
    expect(enviando).toHaveAttribute('aria-disabled', 'true')
    expect(enviando).toHaveAttribute('aria-busy', 'true')
    responder(
      respostaJson(401, {
        erro: { codigo: 'credenciais_invalidas', mensagem: 'E-mail ou senha incorretos' },
      }),
    )
    expect(await screen.findByRole('alert')).toHaveTextContent('E-mail ou senha incorretos')
    expect(screen.getByRole('button', { name: 'Entrar' })).toBeEnabled()
  })

  it('diz como recuperar o acesso (redefinição pelo lava-jato)', async () => {
    logadoComo(null)
    renderizarEm('/login')

    expect(await screen.findByText(/Esqueceu a senha\? Peça ao lava-jato para redefinir/)).toBeInTheDocument()
  })

  it('em tela larga, o e-mail já recebe o foco', async () => {
    logadoComo(null)
    vi.stubGlobal(
      'matchMedia',
      vi.fn((consulta: string) => ({ matches: consulta === '(min-width: 768px)', media: consulta })),
    )
    renderizarEm('/login')

    const email = await screen.findByLabelText('E-mail')
    await waitFor(() => expect(email).toHaveFocus())
  })

  it('no celular, nenhum campo recebe o foco sozinho (o teclado não abre)', async () => {
    logadoComo(null)
    vi.stubGlobal('matchMedia', vi.fn((consulta: string) => ({ matches: false, media: consulta })))
    renderizarEm('/login')

    const email = await screen.findByLabelText('E-mail')
    await new Promise((r) => setTimeout(r, 50))
    expect(email).not.toHaveFocus()
    expect(document.activeElement?.tagName).not.toBe('INPUT')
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

  it('aplica a máscara no celular e deixa o WhatsApp DESMARCADO (consentimento explícito)', async () => {
    logadoComo(null)
    const { usuario } = await abrirAba()

    const celular = screen.getByLabelText('Celular')
    await usuario.type(celular, '81999998888')

    expect(celular).toHaveValue('(81) 99999-8888')
    const whatsapp = screen.getByRole('checkbox', {
      name: 'Quero receber avisos da minha lavagem pelo WhatsApp',
    })
    expect(whatsapp).not.toBeChecked()
    expect(whatsapp).toHaveAccessibleDescription('Você pode mudar isso quando quiser no seu perfil.')
  })

  it('valida ao sair do campo e mostra a regra de senha', async () => {
    logadoComo(null)
    const { usuario } = await abrirAba()

    await usuario.type(screen.getByLabelText('Celular'), '8133334444')
    await usuario.type(screen.getByLabelText('Senha'), 'abcdefgh')
    await usuario.tab()

    expect(screen.getByLabelText('Celular')).toHaveAccessibleDescription(
      /Informe um celular válido com DDD/,
    )
    // A regra continua visível junto com o erro (checklist ao vivo: 8 caracteres ok, número pendente).
    const senha = screen.getByLabelText('Senha')
    expect(senha).toHaveAccessibleDescription(/A senha precisa ter pelo menos uma letra e um número/)
    expect(senha).toHaveAccessibleDescription(/A senha precisa ter: 8 caracteres ou mais, atendido;/)
    expect(senha).toHaveAccessibleDescription(/Um número, pendente;/)
  })

  it('cria a conta com o celular só em dígitos e vai para /cliente', async () => {
    let logado = false
    const fetchFalso = logadoComo(null, {
      'POST /usuarios': () => {
        logado = true
        return respostaJson(201, {
          usuario: { id: 3, nome: 'Carla', papel: 'cliente', deve_trocar_senha: false },
          destino: '/cliente',
        })
      },
      'GET /sessoes/atual': () => sessaoDe(logado ? usuarioFalso('cliente', { nome: 'Carla' }) : null),
    })
    const { usuario, router } = await abrirAba()

    await usuario.type(screen.getByLabelText('Nome'), 'Carla')
    await usuario.type(screen.getByLabelText('E-mail'), 'carla@exemplo.com')
    await usuario.type(screen.getByLabelText('Celular'), '81988887777')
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
      whatsapp_consentimento: true, // marcado pelo clique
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
    await usuario.type(screen.getByLabelText('Celular'), '81988887777')
    await usuario.type(screen.getByLabelText('Senha'), 'lavagem2026')
    await usuario.click(screen.getByRole('button', { name: 'Criar conta' }))

    const email = screen.getByLabelText('E-mail')
    await waitFor(() =>
      expect(email).toHaveAccessibleDescription('Já existe uma conta com esse e-mail'),
    )
    expect(email).toHaveFocus()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()

    // Saída do beco: entrar com o e-mail que já tem conta, já preenchido, foco na senha.
    await usuario.click(screen.getByRole('button', { name: 'Entrar com este e-mail' }))
    expect(await screen.findByRole('heading', { name: 'Acesse sua conta' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Entrar' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByLabelText('E-mail')).toHaveValue('carla@exemplo.com')
    expect(screen.getByLabelText('Senha')).toHaveFocus()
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
    expect(screen.getByLabelText('Celular')).toHaveAccessibleDescription(/Informe o celular/)
  })
})

describe('abas com URL e título', () => {
  it('?aba=criar abre o cadastro, com título e aba da janela próprios', async () => {
    logadoComo(null)
    const usuario = userEvent.setup()
    const { router } = renderizarEm('/login?aba=criar')

    expect(await screen.findByRole('heading', { name: 'Crie sua conta' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Criar conta' })).toHaveAttribute('aria-selected', 'true')
    expect(document.title).toBe('Criar conta · lavajato inteligente')

    await usuario.click(screen.getByRole('tab', { name: 'Entrar' }))
    expect(router.state.location.search).toBe('')
    expect(screen.getByRole('heading', { name: 'Acesse sua conta' })).toBeInTheDocument()
  })

  it('campos são obrigatórios para o leitor de tela e o e-mail serve de usuário', async () => {
    logadoComo(null)
    renderizarEm('/login?aba=criar')

    expect(await screen.findByLabelText('Nome')).toHaveAttribute('aria-required', 'true')
    expect(screen.getByLabelText('E-mail')).toHaveAttribute('autocomplete', 'username')
    expect(screen.getByLabelText('Celular')).toHaveAttribute('inputmode', 'tel')
    expect(screen.getByLabelText('Celular')).not.toHaveAttribute('placeholder')
  })
})

describe('Sair', () => {
  it('apaga a sessão e volta para /login', async () => {
    let logado = true
    const fetchFalso = logadoComo(null, {
      'GET /sessoes/atual': () => sessaoDe(logado ? usuarioFalso('cliente') : null),
      'DELETE /sessoes/atual': () => {
        logado = false
        return new Response(null, { status: 204 })
      },
    })
    const usuario = userEvent.setup()
    const { router } = renderizarEm('/cliente')

    await usuario.click(await screen.findByRole('button', { name: 'Ana Lima Cliente' }))
    await usuario.click(await screen.findByRole('menuitem', { name: 'Sair' }))

    expect(await screen.findByRole('heading', { name: 'Acesse sua conta' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/login')
    expect(fetchFalso.mock.calls.some((c) => c[1]?.method === 'DELETE')).toBe(true)
    expect(await screen.findByText('Você saiu da conta')).toBeInTheDocument()
  })
})
