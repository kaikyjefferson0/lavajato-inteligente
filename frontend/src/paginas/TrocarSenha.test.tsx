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
      expect(screen.queryByRole('link', { name: 'Cancelar' })).not.toBeInTheDocument()
    },
  )

  it('não pede a senha provisória de novo: só senha nova e confirmação', async () => {
    logadoComo(OPERADOR_PROVISORIO)
    renderizarEm('/trocar-senha')

    expect(await screen.findByLabelText('Senha nova')).toHaveAttribute('autocomplete', 'new-password')
    expect(screen.getByLabelText('Confirme a senha nova')).toBeInTheDocument()
    expect(screen.queryByLabelText('Senha provisória')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('Senha atual')).not.toBeInTheDocument()
    expect(
      screen.getAllByRole('button', { name: /^Mostrar / }).map((b) => b.getAttribute('aria-label')),
    ).toEqual(['Mostrar senha nova', 'Mostrar confirmação da senha'])
  })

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

  it('troca mandando só a senha nova e vai para a tela do papel', async () => {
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

    await usuario.type(await screen.findByLabelText('Senha nova'), 'minhasenha9')
    await usuario.type(screen.getByLabelText('Confirme a senha nova'), 'minhasenha9')
    await usuario.click(screen.getByRole('button', { name: 'Criar senha e continuar' }))

    expect(await screen.findByRole('heading', { name: 'Operação' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/operador')
    const troca = fetchFalso.mock.calls.find((c) => c[1]?.method === 'PATCH')
    expect(corpoDe(troca?.[1])).toEqual({ senha_nova: 'minhasenha9' })
  })

  it('repetir a provisória: o erro da API aparece na senha nova, falando em "provisória"', async () => {
    logadoComo(OPERADOR_PROVISORIO, {
      'PATCH /usuarios/eu/senha': () =>
        respostaJson(422, {
          erro: {
            codigo: 'senha_nova_igual',
            mensagem: 'A senha nova precisa ser diferente da atual',
          },
        }),
    })
    const usuario = userEvent.setup()
    renderizarEm('/trocar-senha')

    await usuario.type(await screen.findByLabelText('Senha nova'), 'provisoria1')
    await usuario.type(screen.getByLabelText('Confirme a senha nova'), 'provisoria1')
    await usuario.click(screen.getByRole('button', { name: 'Criar senha e continuar' }))

    const nova = screen.getByLabelText('Senha nova')
    await waitFor(() =>
      expect(nova).toHaveAccessibleDescription(/A senha nova precisa ser diferente da provisória/),
    )
    expect(nova).toHaveFocus()
  })

  it('valida no campo: senha fraca e confirmação diferente, sem chamar a API', async () => {
    const fetchFalso = logadoComo(OPERADOR_PROVISORIO)
    const usuario = userEvent.setup()
    renderizarEm('/trocar-senha')

    await usuario.type(await screen.findByLabelText('Senha nova'), 'fraca')
    await usuario.type(screen.getByLabelText('Confirme a senha nova'), 'outra1234')
    await usuario.click(screen.getByRole('button', { name: 'Criar senha e continuar' }))

    expect(screen.getByLabelText('Senha nova')).toHaveAccessibleDescription(
      /A senha precisa ter pelo menos 8 caracteres/,
    )
    expect(screen.getByLabelText('Confirme a senha nova')).toHaveAccessibleDescription(
      'As senhas não são iguais',
    )
    expect(screen.getByLabelText('Senha nova')).toHaveFocus()
    expect(fetchFalso.mock.calls.some((c) => c[1]?.method === 'PATCH')).toBe(false)
  })

  it('mostra a conta, esconde o menu do usuário (a saída é do formulário) e deixa sair', async () => {
    // Depois do DELETE, o servidor diz que não há sessão (como o real). Sem isso, a nova busca da
    // sessão em /login ainda veria o operador com troca pendente e voltaria para /trocar-senha.
    let logado = true
    logadoComo(null, {
      'GET /sessoes/atual': () => sessaoDe(logado ? OPERADOR_PROVISORIO : null),
      'DELETE /sessoes/atual': () => {
        logado = false
        return new Response(null, { status: 204 })
      },
    })
    const usuario = userEvent.setup()
    const { router } = renderizarEm('/trocar-senha')

    expect(await screen.findByText('ana@exemplo.com')).toBeInTheDocument()
    expect(screen.getByText(/senha que você recebeu do lava-jato é provisória/)).toBeInTheDocument()
    expect(document.title).toBe('Crie sua nova senha · lavajato inteligente')
    expect(screen.queryByRole('button', { name: 'Davi Operador' })).not.toBeInTheDocument()

    await usuario.click(screen.getByRole('button', { name: 'Sair e entrar com outra conta' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/login'))
    expect(await screen.findByText('Você saiu da conta')).toBeInTheDocument()
  })

  it('cliente com a senha redefinida pelo admin vê o motivo certo', async () => {
    logadoComo(usuarioFalso('cliente', { deve_trocar_senha: true }))
    renderizarEm('/cliente')

    expect(await screen.findByRole('heading', { name: 'Crie sua nova senha' })).toBeInTheDocument()
    expect(screen.getByText(/Sua senha foi redefinida pelo lava-jato/)).toBeInTheDocument()
  })
})

describe('troca voluntária (menu do usuário)', () => {
  it('"Trocar senha" no menu abre o formulário com a senha atual, que pode ser cancelado', async () => {
    logadoComo(usuarioFalso('cliente'))
    const usuario = userEvent.setup()
    const { router } = renderizarEm('/cliente')

    await usuario.click(await screen.findByRole('button', { name: 'Ana Lima Cliente' }))
    await usuario.click(await screen.findByRole('menuitem', { name: 'Trocar senha' }))

    expect(await screen.findByRole('heading', { name: 'Trocar senha' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/trocar-senha')
    // O foco vai para o título da tela nova, não volta para o botão do menu.
    await waitFor(() =>
      expect(screen.getByRole('heading', { name: 'Trocar senha' })).toHaveFocus(),
    )
    expect(screen.getByLabelText('Senha atual')).toHaveAttribute('autocomplete', 'current-password')
    expect(
      screen.getAllByRole('button', { name: /^Mostrar / }).map((b) => b.getAttribute('aria-label')),
    ).toEqual(['Mostrar senha atual', 'Mostrar senha nova', 'Mostrar confirmação da senha'])

    await usuario.click(screen.getByRole('link', { name: 'Cancelar' }))
    expect(await screen.findByRole('heading', { name: 'Minha lavagem' })).toBeInTheDocument()
  })

  it('manda a senha atual e a nova', async () => {
    const fetchFalso = logadoComo(usuarioFalso('cliente'), {
      'PATCH /usuarios/eu/senha': () => respostaJson(200, usuarioFalso('cliente')),
    })
    const usuario = userEvent.setup()
    renderizarEm('/trocar-senha')

    await usuario.type(await screen.findByLabelText('Senha atual'), 'senha123')
    await usuario.type(screen.getByLabelText('Senha nova'), 'novasenha7')
    await usuario.type(screen.getByLabelText('Confirme a senha nova'), 'novasenha7')
    await usuario.click(screen.getByRole('button', { name: 'Salvar senha nova' }))

    await waitFor(() =>
      expect(fetchFalso.mock.calls.some((c) => c[1]?.method === 'PATCH')).toBe(true),
    )
    const troca = fetchFalso.mock.calls.find((c) => c[1]?.method === 'PATCH')
    expect(corpoDe(troca?.[1])).toEqual({ senha_atual: 'senha123', senha_nova: 'novasenha7' })
  })

  it('senha atual errada aparece no próprio campo', async () => {
    logadoComo(usuarioFalso('cliente'), {
      'PATCH /usuarios/eu/senha': () =>
        respostaJson(422, {
          erro: { codigo: 'senha_atual_incorreta', mensagem: 'A senha atual não confere' },
        }),
    })
    const usuario = userEvent.setup()
    renderizarEm('/trocar-senha')

    await usuario.type(await screen.findByLabelText('Senha atual'), 'errada123')
    await usuario.type(screen.getByLabelText('Senha nova'), 'novasenha7')
    await usuario.type(screen.getByLabelText('Confirme a senha nova'), 'novasenha7')
    await usuario.click(screen.getByRole('button', { name: 'Salvar senha nova' }))

    const atual = screen.getByLabelText('Senha atual')
    await waitFor(() => expect(atual).toHaveAccessibleDescription('A senha atual não confere'))
    expect(atual).toHaveFocus()
  })

  it('a senha nova igual à atual é barrada antes de enviar', async () => {
    const fetchFalso = logadoComo(usuarioFalso('cliente'))
    const usuario = userEvent.setup()
    renderizarEm('/trocar-senha')

    await usuario.type(await screen.findByLabelText('Senha atual'), 'senha123')
    await usuario.type(screen.getByLabelText('Senha nova'), 'senha123')
    await usuario.type(screen.getByLabelText('Confirme a senha nova'), 'senha123')
    await usuario.click(screen.getByRole('button', { name: 'Salvar senha nova' }))

    expect(screen.getByLabelText('Senha nova')).toHaveAccessibleDescription(
      /A senha nova precisa ser diferente da atual/,
    )
    expect(fetchFalso.mock.calls.some((c) => c[1]?.method === 'PATCH')).toBe(false)
  })

  it('o menu mostra o e-mail e os itens com o papel certo de menu', async () => {
    logadoComo(usuarioFalso('admin', { nome: 'Dono', email: 'dono@lavajato.com' }))
    const usuario = userEvent.setup()
    renderizarEm('/admin')

    const gatilho = await screen.findByRole('button', { name: 'Dono Administrador' })
    expect(gatilho).toHaveAttribute('aria-haspopup', 'menu')
    await usuario.click(gatilho)

    expect(await screen.findByRole('menu')).toHaveTextContent('dono@lavajato.com')
    expect(screen.getAllByRole('menuitem').map((item) => item.textContent)).toEqual([
      'Trocar senha',
      'Sair',
    ])
  })

  it('a marca leva o logado para a tela do papel, não para a página inicial', async () => {
    logadoComo(usuarioFalso('cliente'))
    renderizarEm('/cliente')

    const marca = await screen.findByRole('link', { name: 'lavajato inteligente' })
    await waitFor(() => expect(marca).toHaveAttribute('href', '/cliente'))
  })
})
