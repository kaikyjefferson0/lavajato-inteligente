import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import {
  logadoComo,
  renderizarEm,
  respostaJson,
  sessaoDe,
  usuarioFalso,
} from '@/test/renderizar'

const OPERADOR_PROVISORIO = usuarioFalso('operador', { nome: 'Davi', deve_trocar_senha: true })

function corpoDe(init: RequestInit | undefined): unknown {
  return JSON.parse(String(init?.body))
}

describe('troca obrigatória (senha provisória)', () => {
  it.each(['/operador', '/admin', '/cliente'])(
    'com a troca pendente, %s leva para "Crie sua nova senha"',
    async (url) => {
      logadoComo(OPERADOR_PROVISORIO)

      const { router } = renderizarEm(url)

      expect(await screen.findByRole('heading', { name: 'Crie sua nova senha' })).toBeInTheDocument()
      expect(router.state.location.pathname).toBe('/trocar-senha')
      expect(screen.getByLabelText('Senha provisória')).toHaveAttribute(
        'autocomplete',
        'current-password',
      )
      expect(screen.queryByRole('link', { name: 'Cancelar' })).not.toBeInTheDocument()
    },
  )

  it('depois do login com senha provisória, cai na troca de senha', async () => {
    let logado = false
    logadoComo(null, {
      'POST /sessoes': () => {
        logado = true
        return respostaJson(201, {
          usuario: { id: 1, nome: 'Davi', papel: 'operador', deve_trocar_senha: true },
          destino: '/operador',
        })
      },
      'GET /sessoes/atual': () => sessaoDe(logado ? OPERADOR_PROVISORIO : null),
    })
    const usuario = userEvent.setup()
    const { router } = renderizarEm('/login')

    await usuario.type(await screen.findByLabelText('E-mail'), 'davi@lavajato.com')
    await usuario.type(screen.getByLabelText('Senha'), 'provisoria1')
    await usuario.click(screen.getByRole('button', { name: 'Entrar' }))

    expect(await screen.findByRole('heading', { name: 'Crie sua nova senha' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/trocar-senha')
  })

  it('troca e vai para a tela do papel', async () => {
    let trocou = false
    const fetchFalso = logadoComo(null, {
      'GET /sessoes/atual': () =>
        sessaoDe(trocou ? { ...OPERADOR_PROVISORIO, deve_trocar_senha: false } : OPERADOR_PROVISORIO),
      'PATCH /usuarios/eu/senha': () => {
        trocou = true
        return respostaJson(200, { ...OPERADOR_PROVISORIO, deve_trocar_senha: false })
      },
    })
    const usuario = userEvent.setup()
    const { router } = renderizarEm('/trocar-senha')

    await usuario.type(await screen.findByLabelText('Senha provisória'), 'provisoria1')
    await usuario.type(screen.getByLabelText('Senha nova'), 'minhasenha9')
    await usuario.type(screen.getByLabelText('Confirme a senha nova'), 'minhasenha9')
    await usuario.click(screen.getByRole('button', { name: 'Criar senha e continuar' }))

    expect(await screen.findByRole('heading', { name: 'Operação' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/operador')
    const troca = fetchFalso.mock.calls.find((c) => c[1]?.method === 'PATCH')
    expect(corpoDe(troca?.[1])).toEqual({ senha_atual: 'provisoria1', senha_nova: 'minhasenha9' })
  })

  it('senha atual errada aparece no próprio campo', async () => {
    logadoComo(OPERADOR_PROVISORIO, {
      'PATCH /usuarios/eu/senha': () =>
        respostaJson(422, {
          erro: { codigo: 'senha_atual_incorreta', mensagem: 'A senha atual não confere' },
        }),
    })
    const usuario = userEvent.setup()
    renderizarEm('/trocar-senha')

    await usuario.type(await screen.findByLabelText('Senha provisória'), 'errada123')
    await usuario.type(screen.getByLabelText('Senha nova'), 'minhasenha9')
    await usuario.type(screen.getByLabelText('Confirme a senha nova'), 'minhasenha9')
    await usuario.click(screen.getByRole('button', { name: 'Criar senha e continuar' }))

    const atual = screen.getByLabelText('Senha provisória')
    // Na troca obrigatória o texto usa a palavra da tela: "provisória", não "atual".
    await waitFor(() => expect(atual).toHaveAccessibleDescription('A senha provisória não confere'))
    expect(atual).toHaveFocus()
  })

  it('valida no campo: senha fraca, igual à atual e confirmação diferente', async () => {
    const fetchFalso = logadoComo(OPERADOR_PROVISORIO)
    const usuario = userEvent.setup()
    renderizarEm('/trocar-senha')

    await usuario.type(await screen.findByLabelText('Senha provisória'), 'provisoria1')
    await usuario.type(screen.getByLabelText('Senha nova'), 'provisoria1')
    await usuario.type(screen.getByLabelText('Confirme a senha nova'), 'outra1234')
    await usuario.click(screen.getByRole('button', { name: 'Criar senha e continuar' }))

    expect(screen.getByLabelText('Senha nova')).toHaveAccessibleDescription(
      /A senha nova precisa ser diferente da provisória/,
    )
    expect(screen.getByLabelText('Confirme a senha nova')).toHaveAccessibleDescription(
      'As senhas não são iguais',
    )
    expect(screen.getByLabelText('Senha nova')).toHaveFocus()

    await usuario.clear(screen.getByLabelText('Senha nova'))
    await usuario.type(screen.getByLabelText('Senha nova'), 'fraca')
    expect(screen.getByLabelText('Senha nova')).toHaveAccessibleDescription(
      /A senha precisa ter pelo menos 8 caracteres/,
    )
    expect(fetchFalso.mock.calls.some((c) => c[1]?.method === 'PATCH')).toBe(false)
  })
})

describe('saídas e identificação na troca obrigatória', () => {
  it('mostra a conta, não oferece "Trocar senha" no menu e deixa sair', async () => {
    logadoComo(OPERADOR_PROVISORIO, {
      'DELETE /sessoes/atual': () => new Response(null, { status: 204 }),
    })
    const usuario = userEvent.setup()
    const { router } = renderizarEm('/trocar-senha')

    expect(await screen.findByText('ana@exemplo.com')).toBeInTheDocument()
    expect(screen.getByText(/siga para a operação/)).toBeInTheDocument()
    expect(document.title).toBe('Crie sua nova senha · lavajato inteligente')

    await usuario.click(screen.getByRole('button', { name: 'Davi Operador' }))
    expect(screen.queryByRole('menuitem', { name: 'Trocar senha' })).not.toBeInTheDocument()
    await usuario.keyboard('{Escape}')

    await usuario.click(screen.getByRole('button', { name: 'Sair e entrar com outra conta' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/login'))
  })

  it('cada botão de mostrar senha diz qual campo revela', async () => {
    logadoComo(OPERADOR_PROVISORIO)
    renderizarEm('/trocar-senha')

    await screen.findByLabelText('Senha provisória')
    expect(
      screen.getAllByRole('button', { name: /^Mostrar / }).map((b) => b.getAttribute('aria-label')),
    ).toEqual(['Mostrar senha provisória', 'Mostrar senha nova', 'Mostrar confirmação da senha'])
  })

  it('a marca leva o logado para a tela do papel, não para a página inicial', async () => {
    logadoComo(usuarioFalso('cliente'))
    renderizarEm('/cliente')

    const marca = await screen.findByRole('link', { name: 'lavajato inteligente' })
    await waitFor(() => expect(marca).toHaveAttribute('href', '/cliente'))
  })
})

describe('troca voluntária (menu do usuário)', () => {
  it('"Trocar senha" no menu abre o formulário, que pode ser cancelado', async () => {
    logadoComo(usuarioFalso('cliente'))
    const usuario = userEvent.setup()
    const { router } = renderizarEm('/cliente')

    await usuario.click(await screen.findByRole('button', { name: 'Ana Lima Cliente' }))
    await usuario.click(await screen.findByRole('menuitem', { name: 'Trocar senha' }))

    expect(await screen.findByRole('heading', { name: 'Trocar senha' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/trocar-senha')
    expect(screen.getByLabelText('Senha atual')).toBeInTheDocument()

    await usuario.click(screen.getByRole('link', { name: 'Cancelar' }))
    expect(await screen.findByRole('heading', { name: 'Minha lavagem' })).toBeInTheDocument()
  })

  it('o menu mostra o e-mail e os itens com o papel certo de menu', async () => {
    logadoComo(usuarioFalso('admin', { nome: 'Dono', email: 'dono@lavajato.com' }))
    const usuario = userEvent.setup()
    renderizarEm('/admin')

    const gatilho = await screen.findByRole('button', { name: 'Dono Admin' })
    expect(gatilho).toHaveAttribute('aria-haspopup', 'menu')
    await usuario.click(gatilho)

    expect(await screen.findByRole('menu')).toHaveTextContent('dono@lavajato.com')
    expect(screen.getAllByRole('menuitem').map((item) => item.textContent)).toEqual([
      'Trocar senha',
      'Sair',
    ])
  })
})
