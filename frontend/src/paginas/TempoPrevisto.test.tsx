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

  it('preenche o tempo, liga e salva: os tempos vão antes, e a tela mostra o que o servidor gravou', async () => {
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
    await usuario.click(screen.getByRole('button', { name: 'Salvar' }))

    expect(await screen.findByText('Configurações salvas')).toBeInTheDocument()
    expect(enviados('PATCH', '/servicos/2')).toEqual([{ duracao_min: 75 }])
    expect(enviados('PATCH', /^\/servicos\/[13]$/)).toEqual([]) // só o que mudou
    expect(enviados('PATCH', '/configuracoes')).toEqual([{ vagas: 3, previsao_ativa: true }])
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
    expect(screen.getByText('Há alterações ainda não salvas.')).toBeInTheDocument()

    await usuario.click(screen.getByRole('tab', { name: 'Ao vivo' }))
    await usuario.click(screen.getByRole('tab', { name: 'Configurações' }))

    expect(screen.getByLabelText('Carros lavados ao mesmo tempo')).toHaveValue('4')
    await usuario.click(screen.getByRole('button', { name: 'Informe o tempo da Lavagem completa' }))
    expect(screen.getByLabelText('Lavagem completa: Tempo (minutos)')).toHaveFocus()
  })

  it('valor fora da faixa: erro no próprio campo, foco nele e nada vai para a API', async () => {
    const { enviados } = servidorFalso({ usuario: admin })
    const usuario = userEvent.setup()
    await abrir()

    const vagas = screen.getByLabelText('Carros lavados ao mesmo tempo')
    await usuario.clear(vagas)
    await usuario.type(vagas, '25')
    await usuario.click(screen.getByRole('button', { name: 'Salvar' }))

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
    await usuario.click(screen.getByRole('button', { name: 'Salvar' }))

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

  it('na fila: posição e "Pronto por volta de ... (cerca de ... min)"', async () => {
    servidorFalso({
      config: ligada,
      atendimentos: [
        // Ana já veio antes: Bruno (novo) passa na frente. 2 vagas: 30 ÷ 2 + 30 = 45 min.
        atendimentoFalso({ status: 'aguardando', data_agendada: HOJE, chegada_em: em(-2), cliente_novo: false }),
        naFila('Bruno', 'BBB1111', 1),
      ],
    })
    renderizarEm('/cliente')

    expect(await screen.findByText('Posição na fila: 2º')).toBeInTheDocument()
    expect(await paragrafo('Pronto por volta de 09:45 (cerca de 45 min)')).toBeInTheDocument()
    expect(screen.queryByText(/Bruno|BBB1111/)).not.toBeInTheDocument()
  })

  it('lavando: "Previsão de término"', async () => {
    servidorFalso({
      config: ligada,
      atendimentos: [
        atendimentoFalso({ status: 'em_lavagem', data_agendada: HOJE, chegada_em: em(-20), iniciado_em: em(-10), cliente_novo: true }),
      ],
    })
    renderizarEm('/cliente')

    expect(await screen.findByText('Seu carro está sendo lavado')).toBeInTheDocument()
    expect(await paragrafo('Previsão de término: 09:20')).toBeInTheDocument()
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
    expect(screen.queryByText(/Previsão de término/)).not.toBeInTheDocument()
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

    // Alfa lava (faltam 30): Beto 30 ÷ 2 + 30 = 45 → 09:45; Caio (30 + 30) ÷ 2 + 30 = 60 → 10:00.
    const [beto, caio] = within(fila).getAllByRole('listitem')
    expect(beto).toHaveTextContent('previsão de término 09:45')
    expect(caio).toHaveTextContent('previsão de término 10:00')

    await usuario.click(screen.getByRole('tab', { name: /Em lavagem/ }))
    const lavando = await screen.findByRole('list', { name: 'Carros em lavagem' })
    expect(lavando).toHaveTextContent('termina ~por volta das 09:30')
    await usuario.click(within(lavando).getByRole('button', { name: /Concluir/ }))
    await screen.findByText('Pronto — Alfa (AAA1111)')

    // Vaga livre: Beto 0 + 30 → 09:30; Caio 15 + 30 → 09:45.
    await usuario.click(screen.getByRole('tab', { name: /Fila/ }))
    const depois = await screen.findByRole('list', { name: 'Fila na ordem de atendimento' })
    await waitFor(() => expect(within(depois).getAllByRole('listitem')[0]).toHaveTextContent('previsão de término 09:30'))
    expect(within(depois).getAllByRole('listitem')[1]).toHaveTextContent('previsão de término 09:45')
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
    expect(lavando).not.toHaveTextContent('termina')
  })

  it('com a previsão desligada, nada aparece', async () => {
    servidorFalso({
      usuario: operador,
      atendimentos: [naFila('Beto', 'BBB2222', 5), naFila('Alfa', 'AAA1111', 10, { status: 'em_lavagem', iniciado_em: em(0) })],
    })
    const usuario = userEvent.setup()
    const fila = await abrirNaFila()

    expect(fila).not.toHaveTextContent('previsão')
    await usuario.click(screen.getByRole('tab', { name: /Em lavagem/ }))
    const lavando = await screen.findByRole('list', { name: 'Carros em lavagem' })
    expect(lavando).not.toHaveTextContent(/termina|Passou do tempo/)
  })
})
