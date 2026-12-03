/**
 * Tempo previsto (seção 8): a aba Configurações do /admin, a previsão do /cliente e a do /operador.
 * A API falsa guarda o estado e aplica a mesma fórmula e as mesmas pendências do backend depois de
 * cada ação (regra do CONTRIBUTING). Relógio fixo: quarta, 10/03/2027, 09:00 em Recife (12:00 UTC).
 */
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { renderizarEm, usuarioFalso } from '@/test/renderizar'
import { AGORA, atendimentoFalso, fixarRelogio, HOJE, SERVICOS, servidorFalso } from '@/test/servidorFalso'

beforeEach(() => fixarRelogio())
afterEach(() => vi.useRealTimers())

const admin = usuarioFalso('admin', { id: 7, nome: 'Dona' })
const operador = usuarioFalso('operador', { id: 9, nome: 'Davi' })

/** Instante ISO `minutos` antes (negativo) ou depois do AGORA fixo. */
function em(minutos: number): string {
  return new Date(AGORA.getTime() + minutos * 60_000).toISOString().replace(/\.\d{3}Z$/, '+00:00')
}

function naFila(nome: string, placa: string, chegouHaMin: number, extra = {}) {
  return atendimentoFalso({
    origem: 'balcao',
    nome_cliente: nome,
    placa,
    data_agendada: HOJE,
    horario_agendado: null,
    preco_centavos: null,
    status: 'aguardando',
    chegada_em: em(-chegouHaMin),
    cliente_novo: true,
    ...extra,
  })
}

/** Parágrafo com exatamente este texto (o horário fica num <span> próprio). */
function paragrafo(texto: string) {
  return screen.findByText((_, el) => el?.tagName === 'P' && el.textContent === texto)
}

// --- /admin, aba Configurações ---------------------------------------------------------------

describe('/admin: Configurações > Tempo previsto', () => {
  const semTempo = SERVICOS.map((s) => (s.id === 2 ? { ...s, duracao_min: null } : s))

  async function abrir() {
    renderizarEm('/admin')
    return screen.findByRole('form', { name: 'Tempo previsto' })
  }

  it('com pendência, o interruptor fica bloqueado e diz o que falta em linguagem simples', async () => {
    servidorFalso({ usuario: admin, servicos: semTempo })
    await abrir()

    const interruptor = screen.getByRole('switch', { name: 'Mostrar tempo previsto para o cliente' })
    expect(interruptor).toHaveAttribute('aria-disabled', 'true')
    expect(interruptor).toHaveAttribute('aria-checked', 'false')
    expect(interruptor).toHaveAccessibleDescription(/Informe o tempo da Lavagem completa/)
    expect(screen.getByText('Informe o tempo da Lavagem completa')).toBeInTheDocument()

    // Tocar não liga.
    await userEvent.setup().click(interruptor)
    expect(interruptor).toHaveAttribute('aria-checked', 'false')
  })

  it('preenche o tempo, liga e salva numa chamada só, e a tela mostra o que o servidor gravou', async () => {
    const { estado, enviados } = servidorFalso({ usuario: admin, servicos: semTempo })
    const usuario = userEvent.setup()
    await abrir()

    const campo = screen.getByLabelText('Lavagem completa: Tempo (minutos)')
    expect(campo).toHaveAttribute('inputmode', 'numeric')
    await usuario.type(campo, '75')
    const interruptor = screen.getByRole('switch', { name: 'Mostrar tempo previsto para o cliente' })
    expect(interruptor).not.toHaveAttribute('aria-disabled')
    expect(screen.queryByText('Para ligar, falta:')).not.toBeInTheDocument()
    await usuario.click(interruptor)
    await usuario.clear(screen.getByLabelText('Carros lavados ao mesmo tempo'))
    await usuario.type(screen.getByLabelText('Carros lavados ao mesmo tempo'), '3')
    await usuario.click(screen.getByRole('button', { name: 'Salvar tempo previsto' }))

    expect(await screen.findByText('Tempo previsto salvo')).toBeInTheDocument()
    // Uma chamada: vagas, interruptor e só os tempos que mudaram.
    expect(enviados('PATCH', '/configuracoes')).toEqual([{ vagas: 3, previsao_ativa: true, duracoes: { '2': 75 } }])
    expect(enviados('PATCH', /^\/servicos\//)).toEqual([])
    expect(estado.servicos.find((s) => s.id === 2)?.duracao_min).toBe(75)
    expect(estado.config).toMatchObject({ vagas: 3, previsao_ativa: true })
    await waitFor(() =>
      expect(screen.getByRole('switch', { name: 'Mostrar tempo previsto para o cliente' })).toHaveAttribute(
        'aria-checked',
        'true',
      ),
    )
    expect(screen.getByLabelText('Carros lavados ao mesmo tempo')).toHaveValue('3')
  })

  it('ligado, um erro de digitação não desliga o interruptor; desligado, a pendência diz a faixa', async () => {
    servidorFalso({ usuario: admin, config: { previsao_ativa: true } })
    const usuario = userEvent.setup()
    await abrir()
    const vagas = screen.getByLabelText('Carros lavados ao mesmo tempo')
    const interruptor = screen.getByRole('switch', { name: 'Mostrar tempo previsto para o cliente' })

    await usuario.clear(vagas)
    await usuario.type(vagas, '25')
    expect(interruptor).toHaveAttribute('aria-checked', 'true')
    expect(interruptor).not.toHaveAttribute('aria-disabled')

    await usuario.click(interruptor)
    expect(interruptor).toHaveAttribute('aria-checked', 'false')
    expect(interruptor).toHaveAttribute('aria-disabled', 'true')
    expect(screen.getByText('Carros lavados ao mesmo tempo: de 1 a 20')).toBeInTheDocument()
  })

  it('trocar de aba não perde o que foi digitado, e a pendência leva ao campo', async () => {
    servidorFalso({ usuario: admin, servicos: semTempo })
    const usuario = userEvent.setup()
    await abrir()
    const vagas = screen.getByLabelText('Carros lavados ao mesmo tempo')
    await usuario.clear(vagas)
    await usuario.type(vagas, '4')
    expect(screen.getByText('Há alterações no tempo previsto ainda não salvas.')).toBeInTheDocument()

    await usuario.click(screen.getByRole('tab', { name: 'Ao vivo' }))
    await usuario.click(screen.getByRole('tab', { name: 'Configurações' }))

    expect(screen.getByLabelText('Carros lavados ao mesmo tempo')).toHaveValue('4')
    await usuario.click(screen.getByRole('button', { name: 'Informe o tempo da Lavagem completa' }))
    expect(screen.getByLabelText('Lavagem completa: Tempo (minutos)')).toHaveFocus()
  })

  it('sair com alteração não salva pergunta; "Continuar editando" fica, "Sair sem salvar" sai', async () => {
    const { enviados } = servidorFalso({ usuario: admin })
    const usuario = userEvent.setup()
    const { router } = renderizarEm('/admin')
    await screen.findByRole('form', { name: 'Tempo previsto' })
    const vagas = screen.getByLabelText('Carros lavados ao mesmo tempo')
    await usuario.clear(vagas)
    await usuario.type(vagas, '5')

    await usuario.click(screen.getByRole('link', { name: 'Abrir operação' }))
    const pergunta = await screen.findByRole('alertdialog', { name: 'Sair sem salvar?' })
    expect(within(pergunta).getByRole('button', { name: 'Continuar editando' })).toHaveFocus()
    await usuario.click(within(pergunta).getByRole('button', { name: 'Continuar editando' }))
    expect(router.state.location.pathname).toBe('/admin')
    // O foco volta ao link usado, não cai no <body>.
    await waitFor(() => expect(screen.getByRole('link', { name: 'Abrir operação' })).toHaveFocus())
    expect(screen.getByLabelText('Carros lavados ao mesmo tempo')).toHaveValue('5')

    await usuario.click(screen.getByRole('link', { name: 'Abrir operação' }))
    await usuario.click(await screen.findByRole('button', { name: 'Sair sem salvar' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/operador'))
    expect(enviados('PATCH', '/configuracoes')).toEqual([])
  })

  it('sem alteração, sai direto; o "Sair" do menu também pergunta', async () => {
    servidorFalso({ usuario: admin })
    const usuario = userEvent.setup()
    const { router } = renderizarEm('/admin')
    await screen.findByRole('form', { name: 'Tempo previsto' })
    const vagas = screen.getByLabelText('Carros lavados ao mesmo tempo')
    await usuario.clear(vagas)
    await usuario.type(vagas, '5')

    await usuario.click(screen.getByRole('button', { name: /Dona/ }))
    await usuario.click(await screen.findByRole('menuitem', { name: 'Sair' }))
    expect(await screen.findByRole('alertdialog', { name: 'Sair sem salvar?' })).toBeInTheDocument()
    await usuario.click(screen.getByRole('button', { name: 'Continuar editando' }))
    expect(router.state.location.pathname).toBe('/admin')

    await usuario.clear(vagas)
    await usuario.type(vagas, '2') // volta ao salvo: nada pendente
    await usuario.click(screen.getByRole('link', { name: 'Abrir operação' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/operador'))
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
  })

  it('valor fora da faixa: erro no próprio campo, foco nele e nada vai para a API', async () => {
    const { enviados } = servidorFalso({ usuario: admin })
    const usuario = userEvent.setup()
    await abrir()

    const vagas = screen.getByLabelText('Carros lavados ao mesmo tempo')
    await usuario.clear(vagas)
    await usuario.type(vagas, '25')
    await usuario.click(screen.getByRole('button', { name: 'Salvar tempo previsto' }))

    expect(await screen.findByText('Informe um número de 1 a 20')).toBeInTheDocument()
    expect(vagas).toHaveFocus()
    expect(vagas).toHaveAttribute('aria-invalid', 'true')
    expect(enviados('PATCH', '/configuracoes')).toEqual([])
  })

  it('422 previsao_incompleta do servidor aparece no campo certo e o interruptor volta a desligado', async () => {
    const { estado } = servidorFalso({ usuario: admin })
    // Outra pessoa apaga o tempo da "Completa com cera" enquanto o admin edita.
    estado.antes = (metodo, caminho) => {
      if (metodo === 'PATCH' && caminho === '/configuracoes') estado.servicos[2]!.duracao_min = null
    }
    const usuario = userEvent.setup()
    await abrir()

    await usuario.click(screen.getByRole('switch', { name: 'Mostrar tempo previsto para o cliente' }))
    await usuario.click(screen.getByRole('button', { name: 'Salvar tempo previsto' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Não deu para ligar o tempo previsto')
    const campo = screen.getByLabelText('Completa com cera: Tempo (minutos)')
    expect(campo).toHaveAttribute('aria-invalid', 'true')
    expect(campo).toHaveAccessibleDescription(/Informe o tempo da Completa com cera/)
    expect(campo).toHaveFocus()
    expect(screen.getByRole('switch', { name: 'Mostrar tempo previsto para o cliente' })).toHaveAttribute(
      'aria-checked',
      'false',
    )
    expect(estado.config.previsao_ativa).toBe(false)
  })
})

// --- /cliente --------------------------------------------------------------------------------

describe('/cliente: previsão do próprio atendimento', () => {
  const ligada = { previsao_ativa: true }

  it('na fila: posição, "Pronto por volta de ..." e "(cerca de ... min)" embaixo', async () => {
    servidorFalso({
      config: ligada,
      atendimentos: [
        // Ana já veio antes: Bruno (novo) passa na frente. 2 vagas livres: os dois começam já.
        atendimentoFalso({ status: 'aguardando', data_agendada: HOJE, chegada_em: em(-2), cliente_novo: false }),
        naFila('Bruno', 'BBB1111', 1),
      ],
    })
    renderizarEm('/cliente')

    expect(await screen.findByText('Posição na fila: 2º')).toBeInTheDocument()
    expect(await paragrafo('Pronto por volta de 09:30(cerca de 30 min)')).toBeInTheDocument()
    expect(screen.getByText('(cerca de 30 min)')).toHaveAttribute('aria-hidden', 'true')
    expect(screen.queryByText(/Bruno|BBB1111/)).not.toBeInTheDocument()
  })

  it('lavando: o mesmo "Pronto por volta de"', async () => {
    servidorFalso({
      config: ligada,
      atendimentos: [
        atendimentoFalso({ status: 'em_lavagem', data_agendada: HOJE, chegada_em: em(-20), iniciado_em: em(-10), cliente_novo: true }),
      ],
    })
    renderizarEm('/cliente')

    expect(await screen.findByText('Seu carro está sendo lavado')).toBeInTheDocument()
    expect(await paragrafo('Pronto por volta de 09:20')).toBeInTheDocument()
    expect(screen.queryByText(/cerca de/)).not.toBeInTheDocument()
  })

  it('atrasado: diz que está levando mais, sem horário no passado', async () => {
    servidorFalso({
      config: ligada,
      atendimentos: [
        atendimentoFalso({ status: 'em_lavagem', data_agendada: HOJE, chegada_em: em(-50), iniciado_em: em(-40), cliente_novo: true }),
      ],
    })
    renderizarEm('/cliente')

    expect(await screen.findByText('Está levando um pouco mais que o previsto')).toBeInTheDocument()
    expect(screen.queryByText(/Pronto por volta de/)).not.toBeInTheDocument()
  })

  it('com a previsão desligada, nada aparece', async () => {
    const { enviados } = servidorFalso({
      atendimentos: [atendimentoFalso({ status: 'aguardando', data_agendada: HOJE, chegada_em: em(-2), cliente_novo: true })],
    })
    renderizarEm('/cliente')

    expect(await screen.findByText('Posição na fila: 1º')).toBeInTheDocument()
    await waitFor(() => expect(enviados('GET', '/fila').length).toBeGreaterThan(0))
    expect(screen.queryByText(/Pronto por volta|Previsão de término|previsto/)).not.toBeInTheDocument()
  })
})

// --- /operador -------------------------------------------------------------------------------

describe('/operador: previsão na fila e em lavagem', () => {
  async function abrirNaFila() {
    renderizarEm('/operador')
    await screen.findByRole('region', { name: 'Próximo da fila' })
    return screen.findByRole('list', { name: 'Fila na ordem de atendimento' })
  }

  it('cada item da fila mostra a previsão e ela se recalcula depois de Concluir', async () => {
    servidorFalso({
      usuario: operador,
      config: { previsao_ativa: true },
      atendimentos: [
        naFila('Alfa', 'AAA1111', 10, { status: 'em_lavagem', iniciado_em: em(0) }),
        naFila('Beto', 'BBB2222', 5),
        naFila('Caio', 'CCC3333', 4),
      ],
    })
    const usuario = userEvent.setup()
    const fila = await abrirNaFila()

    // Alfa lava até 09:30; a outra vaga está livre: Beto 09:00 → 09:30; Caio espera a primeira
    // vaga que liberar (09:30) → 10:00.
    const [beto, caio] = within(fila).getAllByRole('listitem')
    expect(beto).toHaveTextContent('Termina ~por volta das 09:30')
    expect(caio).toHaveTextContent('Termina ~por volta das 10:00')
    expect(screen.getByRole('region', { name: 'Próximo da fila' })).toHaveTextContent('Termina ~por volta das 09:30')

    await usuario.click(screen.getByRole('tab', { name: /Em lavagem/ }))
    const lavando = await screen.findByRole('list', { name: 'Carros em lavagem' })
    expect(lavando).toHaveTextContent('Termina ~por volta das 09:30')
    await usuario.click(within(lavando).getByRole('button', { name: /Concluir/ }))
    await screen.findByText('Pronto — Alfa (AAA1111)')

    // As duas vagas livres: Beto e Caio começam já → 09:30.
    await usuario.click(screen.getByRole('tab', { name: /Fila/ }))
    const depois = await screen.findByRole('list', { name: 'Fila na ordem de atendimento' })
    await waitFor(() =>
      expect(within(depois).getAllByRole('listitem')[1]).toHaveTextContent('Termina ~por volta das 09:30'),
    )
    expect(within(depois).getAllByRole('listitem')[0]).toHaveTextContent('Termina ~por volta das 09:30')
  })

  it('carro que passou do tempo ganha o selo "Passou do tempo", com texto', async () => {
    servidorFalso({
      usuario: operador,
      config: { previsao_ativa: true },
      atendimentos: [naFila('Alfa', 'AAA1111', 50, { status: 'em_lavagem', iniciado_em: em(-40) })],
    })
    const usuario = userEvent.setup()
    renderizarEm('/operador')
    await screen.findByRole('region', { name: 'Próximo da fila' })

    await usuario.click(screen.getByRole('tab', { name: /Em lavagem/ }))
    const lavando = await screen.findByRole('list', { name: 'Carros em lavagem' })
    expect(within(lavando).getByText('Passou do tempo')).toBeInTheDocument()
    expect(lavando).not.toHaveTextContent('Termina')
  })

  it('o atraso aparece no contador da aba "Em lavagem", com texto, de qualquer aba', async () => {
    servidorFalso({
      usuario: operador,
      config: { previsao_ativa: true },
      atendimentos: [
        naFila('Alfa', 'AAA1111', 50, { status: 'em_lavagem', iniciado_em: em(-40) }),
        naFila('Beto', 'BBB2222', 5),
      ],
    })
    await abrirNaFila()

    const aba = screen.getByRole('tab', { name: /Em lavagem/ })
    expect(aba).toHaveAccessibleName(/1 passou do tempo/)
    expect(within(aba).getByText('1 passou do tempo')).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: /Fila/ })).toHaveAttribute('aria-selected', 'true')
  })

  it('com a previsão desligada, nada aparece', async () => {
    servidorFalso({
      usuario: operador,
      atendimentos: [naFila('Beto', 'BBB2222', 5), naFila('Alfa', 'AAA1111', 10, { status: 'em_lavagem', iniciado_em: em(0) })],
    })
    const usuario = userEvent.setup()
    const fila = await abrirNaFila()

    expect(fila).not.toHaveTextContent('Termina')
    await usuario.click(screen.getByRole('tab', { name: /Em lavagem/ }))
    const lavando = await screen.findByRole('list', { name: 'Carros em lavagem' })
    expect(lavando).not.toHaveTextContent(/Termina|Passou do tempo/)
  })
})
