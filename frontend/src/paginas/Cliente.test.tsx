import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { renderizarEm, usuarioFalso } from '@/test/renderizar'
import { AMANHA, atendimentoFalso, fixarRelogio, HOJE, servidorFalso } from '@/test/servidorFalso'

beforeEach(() => fixarRelogio())
afterEach(() => vi.useRealTimers())

function radio(nome: RegExp | string) {
  return screen.getByRole('radio', { name: nome })
}

async function abrirAgendar() {
  renderizarEm('/cliente')
  expect(await screen.findByRole('heading', { name: 'Agendar lavagem' })).toBeInTheDocument()
  // Os horários do primeiro dia (hoje) já aparecem.
  await screen.findByRole('group', { name: 'Horário' })
}

describe('Agendar lavagem', () => {
  it('mostra os tipos em cartões, os próximos dias abertos e os horários com as vagas', async () => {
    servidorFalso({ ocupados: { [`${HOJE} 10:00`]: 1 } })
    await abrirAgendar()

    expect(radio(/Lavagem simples.*R\$ 30,00.*30 min/)).toBeInTheDocument()
    // Quarta 09:00: hoje, amanhã (qui), sex, sáb, seg... domingo fica de fora.
    const dias = within(screen.getByRole('group', { name: 'Dia' })).getAllByRole('radio')
    expect(dias.map((d) => d.closest('label')?.textContent)).toEqual([
      'Hoje',
      'Amanhã',
      'sex 12/03',
      'sáb 13/03',
      'seg 15/03',
      'ter 16/03',
      'qua 17/03',
    ])
    expect(radio('Hoje')).toBeChecked()
    // 09:00 + 30 min de antecedência: começa às 09:30.
    expect(radio(/^09:30/)).toHaveAccessibleName('09:30 2 vagas')
    expect(radio(/^10:00/)).toHaveAccessibleName('10:00 1 vaga')
  })

  it('horário lotado fica desabilitado com o texto "Lotado"', async () => {
    servidorFalso({ ocupados: { [`${HOJE} 10:00`]: 2 } })
    const usuario = userEvent.setup()
    await abrirAgendar()

    const lotado = radio(/^10:00/)
    expect(lotado).toBeDisabled()
    expect(lotado).toHaveAccessibleName('10:00 Lotado')

    await usuario.click(lotado.closest('label')!)
    expect(lotado).not.toBeChecked()
    await usuario.click(radio(/^10:30/))
    expect(radio(/^10:30/)).toBeChecked()
  })

  it('se o horário lota enquanto a pessoa escolhe, explica em linguagem simples e atualiza a grade', async () => {
    const { estado } = servidorFalso()
    const usuario = userEvent.setup()
    await abrirAgendar()

    await usuario.click(radio(/Lavagem completa/))
    await usuario.click(radio(/^10:30/))
    await usuario.type(screen.getByLabelText('Placa'), 'abc1d23')
    await usuario.type(screen.getByLabelText('Modelo'), 'Gol')
    // Outra pessoa pega as duas vagas das 10:30 no mesmo instante.
    estado.antes = (metodo) => {
      if (metodo === 'POST') estado.ocupados[`${HOJE} 10:30`] = 2
    }
    await usuario.click(screen.getByRole('button', { name: 'Confirmar agendamento' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Esse horário acabou de lotar, escolha outro.')
    await waitFor(() => expect(radio(/^10:30/)).toBeDisabled())
    expect(radio(/^10:30/)).toHaveAccessibleName('10:30 Lotado')
    expect(radio(/^10:30/)).not.toBeChecked()
  })

  it('agenda e passa a mostrar o pedido, com o corpo certo para a API', async () => {
    const { enviados } = servidorFalso()
    const usuario = userEvent.setup()
    await abrirAgendar()

    await usuario.click(radio(/Lavagem simples/))
    await usuario.click(radio('Amanhã'))
    await usuario.click(await screen.findByRole('radio', { name: /^11:00/ }))
    // O resumo junta as escolhas logo acima do botão.
    expect(screen.getByText('Lavagem simples', { selector: 'p[aria-live] .font-semibold' }).closest('p')).toHaveTextContent(
      /^Lavagem simples · Amanhã, 11\/03 às 11:00 · R\$ 30,00$/,
    )
    await usuario.type(screen.getByLabelText('Placa'), 'abc-1d23')
    await usuario.type(screen.getByLabelText('Modelo'), 'Onix prata')
    await usuario.click(screen.getByRole('button', { name: 'Confirmar agendamento' }))

    expect(await screen.findByRole('heading', { name: 'Minha lavagem' })).toBeInTheDocument()
    expect(screen.getByText('Agendado')).toBeInTheDocument()
    expect(screen.getByText('amanhã, 11/03 às 11:00')).toBeInTheDocument()
    // O formulário desmonta ao virar o cartão: o aviso e o foco ainda precisam acontecer.
    expect(await screen.findByText('Lavagem agendada para amanhã, 11/03 às 11:00')).toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Minha lavagem', level: 1 })).toHaveFocus())
    expect(enviados('POST', '/atendimentos')).toEqual([
      { servico_id: 1, data: AMANHA, horario: '11:00', placa: 'ABC1D23', modelo: 'Onix prata', avisar_whatsapp: false },
    ])
  })

  it('placa com máscara e validação no campo, sem chamar a API', async () => {
    const { enviados } = servidorFalso()
    const usuario = userEvent.setup()
    await abrirAgendar()

    const placa = screen.getByLabelText('Placa')
    await usuario.type(placa, 'ab-c1d2 3x')
    expect(placa).toHaveValue('ABC1D23')
    expect(placa).toHaveAttribute('inputmode', 'text')
    expect(placa).toHaveAttribute('autocapitalize', 'characters')
    expect(placa).toHaveAttribute('autocomplete', 'off')

    await usuario.clear(placa)
    await usuario.type(placa, 'AB12')
    await usuario.click(radio(/Lavagem simples/))
    await usuario.click(radio(/^10:00/))
    await usuario.type(screen.getByLabelText('Modelo'), 'Gol')
    await usuario.click(screen.getByRole('button', { name: 'Confirmar agendamento' }))

    expect(placa).toHaveFocus()
    expect(placa).toHaveAccessibleDescription(/Informe uma placa válida, como ABC1D23 ou ABC1234/)
    expect(enviados('POST', '/atendimentos')).toEqual([])
  })

  it('sem escolher a lavagem e o horário, foca o primeiro erro', async () => {
    servidorFalso()
    const usuario = userEvent.setup()
    await abrirAgendar()

    await usuario.click(screen.getByRole('button', { name: 'Confirmar agendamento' }))

    expect(screen.getByText('Escolha o tipo de lavagem')).toBeInTheDocument()
    expect(screen.getByText('Escolha um horário')).toBeInTheDocument()
    expect(radio(/Lavagem simples/)).toHaveFocus()
  })

  it('placa e modelo vêm preenchidos com os do último atendimento', async () => {
    servidorFalso({
      atendimentos: [
        atendimentoFalso({ placa: 'OLD1234', modelo: 'Uno', status: 'entregue', data_agendada: '2027-02-01' }),
        atendimentoFalso({ placa: 'QWE1R23', modelo: 'Onix prata', status: 'cancelado' }),
      ],
    })
    await abrirAgendar()

    expect(screen.getByLabelText('Placa')).toHaveValue('QWE1R23')
    expect(screen.getByLabelText('Modelo')).toHaveValue('Onix prata')
  })

  it('o aviso do WhatsApp começa desmarcado e só vai true se a pessoa marcar', async () => {
    const { enviados, estado } = servidorFalso()
    const usuario = userEvent.setup()
    await abrirAgendar()

    const caixa = screen.getByRole('checkbox', { name: 'Me avise no WhatsApp quando meu carro ficar pronto' })
    expect(caixa).not.toBeChecked()
    await usuario.click(caixa)
    await usuario.click(radio(/Lavagem simples/))
    await usuario.click(radio(/^10:00/))
    await usuario.type(screen.getByLabelText('Placa'), 'ABC1234')
    await usuario.type(screen.getByLabelText('Modelo'), 'Gol')
    await usuario.click(screen.getByRole('button', { name: 'Confirmar agendamento' }))

    await screen.findByRole('heading', { name: 'Minha lavagem' })
    expect(enviados('POST', '/atendimentos')[0]).toMatchObject({ avisar_whatsapp: true })
    expect(estado.usuario.whatsapp_consentimento).toBe(true)
  })

  it('quem já consentiu vê a caixa marcada e "Você já recebe avisos pelo WhatsApp"', async () => {
    servidorFalso({ usuario: usuarioFalso('cliente', { whatsapp_consentimento: true }) })
    await abrirAgendar()

    const caixa = screen.getByRole('checkbox', { name: 'Me avise no WhatsApp quando meu carro ficar pronto' })
    expect(caixa).toBeChecked()
    expect(caixa).toHaveAccessibleDescription(/Você já recebe avisos pelo WhatsApp/)
    expect(screen.getByRole('link', { name: 'Meu perfil' })).toHaveAttribute('href', '/perfil')
  })
})

describe('Pedido ativo', () => {
  it('diz o horário de chegar e até quando vai a tolerância', async () => {
    servidorFalso({ atendimentos: [atendimentoFalso({ horario_agendado: '16:00' })] })
    renderizarEm('/cliente')

    expect(await screen.findByText('16:15')).toBeInTheDocument()
    expect(screen.getByText(/Chegue às/)).toHaveTextContent(
      'Chegue às 16:00 (tolerância até 16:15). Depois disso, o horário fica livre para outra pessoa.',
    )
  })

  it('mostra o status, a data, o serviço e a placa, com Remarcar e Cancelar', async () => {
    servidorFalso({ atendimentos: [atendimentoFalso({ placa: 'ABC1D23', modelo: 'Gol' })] })
    renderizarEm('/cliente')

    expect(await screen.findByText('Agendado')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Minha lavagem' })).toBeInTheDocument()
    expect(screen.getByText('amanhã, 11/03 às 10:00')).toBeInTheDocument()
    expect(screen.getByText('Lavagem simples')).toBeInTheDocument()
    expect(screen.getByText(/ABC1D23/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Remarcar' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Cancelar agendamento' })).toBeInTheDocument()
  })

  it('cancela pelo Dialog de confirmação e volta para "Agendar lavagem"', async () => {
    const { enviados } = servidorFalso({ atendimentos: [atendimentoFalso({ id: 7 })] })
    const usuario = userEvent.setup()
    renderizarEm('/cliente')

    await usuario.click(await screen.findByRole('button', { name: 'Cancelar agendamento' }))
    const dialogo = screen.getByRole('alertdialog', { name: 'Cancelar o agendamento?' })
    expect(dialogo).toHaveAccessibleDescription(/amanhã, 11\/03 às 10:00/)
    // "Voltar" já vem com o foco e fecha sem cancelar; o foco volta ao botão que abriu.
    const voltar = within(dialogo).getByRole('button', { name: 'Voltar' })
    expect(voltar).toHaveFocus()
    await usuario.click(voltar)
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Cancelar agendamento' })).toHaveFocus())
    expect(enviados('PATCH', '/atendimentos/7/status')).toEqual([])

    await usuario.click(screen.getByRole('button', { name: 'Cancelar agendamento' }))
    await usuario.click(screen.getByRole('button', { name: 'Sim, cancelar' }))

    expect(await screen.findByRole('heading', { name: 'Agendar lavagem' })).toBeInTheDocument()
    expect(enviados('PATCH', '/atendimentos/7/status')).toEqual([{ status: 'cancelado', status_atual: 'agendado' }])
    expect(await screen.findByText('Agendamento cancelado')).toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Agendar lavagem', level: 1 })).toHaveFocus())
  })

  it('remarca reaproveitando a escolha de data e horário', async () => {
    const { enviados } = servidorFalso({ atendimentos: [atendimentoFalso({ id: 8 })] })
    const usuario = userEvent.setup()
    renderizarEm('/cliente')

    await usuario.click(await screen.findByRole('button', { name: 'Remarcar' }))
    // Já vem no dia marcado, com o foco no título e o horário atual identificado.
    expect(screen.getByRole('heading', { name: 'Escolha a nova data', level: 3 })).toHaveFocus()
    expect(radio('Amanhã')).toBeChecked()
    expect(await screen.findByRole('radio', { name: '10:00 Seu horário' })).toBeDisabled()
    await usuario.click(radio('sex 12/03'))
    await usuario.click(await screen.findByRole('radio', { name: /^15:30/ }))
    await usuario.click(screen.getByRole('button', { name: 'Confirmar nova data' }))

    expect(await screen.findByText('sexta-feira, 12/03 às 15:30')).toBeInTheDocument()
    expect(enviados('PATCH', '/atendimentos/8')).toEqual([{ data: '2027-03-12', horario: '15:30' }])
    expect(screen.queryByRole('button', { name: 'Confirmar nova data' })).not.toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Remarcar' })).toHaveFocus())
  })
})

describe('Acompanhar a lavagem', () => {
  function balcao(nome: string, placa: string, chegada: string) {
    return atendimentoFalso({
      origem: 'balcao',
      nome_cliente: nome,
      placa,
      data_agendada: HOJE,
      horario_agendado: null,
      status: 'aguardando',
      chegada_em: chegada,
      cliente_novo: true,
    })
  }

  function etapaAtual() {
    const etapas = screen.getByRole('list', { name: 'Etapas da lavagem' })
    return within(etapas)
      .getAllByRole('listitem')
      .find((e) => e.getAttribute('aria-current') === 'step')
  }

  it('na fila: "Posição na fila: 3º", na etapa Na fila, sem remarcar nem cancelar e sem dado dos outros', async () => {
    const { enviados } = servidorFalso({
      atendimentos: [
        // Ana já veio antes (Retorno): os dois novos passam na frente (N=2).
        atendimentoFalso({ status: 'aguardando', data_agendada: HOJE, chegada_em: '2027-03-10T11:58:00+00:00', cliente_novo: false }),
        balcao('Bruno', 'BBB1111', '2027-03-10T11:59:00+00:00'),
        balcao('Caio', 'CCC1111', '2027-03-10T12:00:00+00:00'),
      ],
    })
    renderizarEm('/cliente')

    expect(await screen.findByText('Posição na fila: 3º')).toBeInTheDocument()
    expect(etapaAtual()).toHaveTextContent('Na fila (agora)')
    expect(screen.getByText('Agendado')).toHaveTextContent('Agendado (feito)')
    expect(screen.getByText('08:58')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Remarcar' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancelar agendamento' })).not.toBeInTheDocument()
    expect(screen.queryByText(/Bruno|Caio|BBB1111/)).not.toBeInTheDocument()
    expect(enviados('GET', '/fila').length).toBeGreaterThan(0)
  })

  it('o primeiro da fila sabe que é o próximo', async () => {
    servidorFalso({
      atendimentos: [atendimentoFalso({ status: 'aguardando', data_agendada: HOJE, chegada_em: '2027-03-10T11:58:00+00:00', cliente_novo: true })],
    })
    renderizarEm('/cliente')

    expect(await screen.findByText('Posição na fila: 1º')).toBeInTheDocument()
    expect(screen.getByText(/Você é o próximo a lavar/)).toBeInTheDocument()
  })

  it('lavando: "Seu carro está sendo lavado", na etapa Lavando', async () => {
    servidorFalso({
      atendimentos: [
        atendimentoFalso({
          status: 'em_lavagem',
          data_agendada: HOJE,
          chegada_em: '2027-03-10T11:40:00+00:00',
          iniciado_em: '2027-03-10T11:50:00+00:00',
          cliente_novo: true,
        }),
      ],
    })
    renderizarEm('/cliente')

    expect(await screen.findByText('Seu carro está sendo lavado')).toBeInTheDocument()
    expect(etapaAtual()).toHaveTextContent('Lavando (agora)')
    expect(screen.getByText('08:50')).toBeInTheDocument()
  })

  it('pronto: "Seu carro está pronto para retirada", na última etapa', async () => {
    servidorFalso({
      atendimentos: [
        atendimentoFalso({
          status: 'concluido',
          data_agendada: HOJE,
          chegada_em: '2027-03-10T11:00:00+00:00',
          iniciado_em: '2027-03-10T11:10:00+00:00',
          concluido_em: '2027-03-10T11:45:00+00:00',
          cliente_novo: true,
        }),
      ],
    })
    renderizarEm('/cliente')

    expect(await screen.findByText('Seu carro está pronto para retirada')).toBeInTheDocument()
    expect(etapaAtual()).toHaveTextContent('Pronto (agora)')
    expect(screen.getByText('Lavando')).toHaveTextContent('Lavando (feito)')
  })

  it('quando o operador conclui, a tela muda para Pronto na próxima atualização', async () => {
    const { estado } = servidorFalso({
      atendimentos: [
        atendimentoFalso({ id: 50, status: 'em_lavagem', data_agendada: HOJE, chegada_em: '2027-03-10T11:40:00+00:00', iniciado_em: '2027-03-10T11:50:00+00:00', cliente_novo: true }),
      ],
    })
    const { queryClient } = renderizarEm('/cliente')
    await screen.findByText('Seu carro está sendo lavado')

    // Do outro lado, o operador toca "Concluir"; o SSE (ou o plano B) busca de novo.
    Object.assign(estado.atendimentos[0]!, { status: 'concluido', concluido_em: '2027-03-10T12:00:00+00:00' })
    await queryClient.refetchQueries({ queryKey: ['atendimentos'] })

    expect(await screen.findByText('Seu carro está pronto para retirada')).toBeInTheDocument()
  })

  it('sem o tempo real no ar, a consulta do pedido ativo repete a cada 30 s (plano B)', async () => {
    servidorFalso({
      atendimentos: [atendimentoFalso({ status: 'aguardando', data_agendada: HOJE, chegada_em: '2027-03-10T11:58:00+00:00', cliente_novo: true })],
    })
    const { queryClient } = renderizarEm('/cliente')
    await screen.findByText('Posição na fila: 1º')

    const opcoes = queryClient.getQueryCache().find({ queryKey: ['atendimentos', 'meus'] })!.options as {
      refetchInterval: (q: unknown) => number | false
    }
    const consulta = queryClient.getQueryCache().find({ queryKey: ['atendimentos', 'meus'] })!
    expect(opcoes.refetchInterval(consulta)).toBe(30_000)
    expect(queryClient.getQueryCache().find({ queryKey: ['fila'] })!.options).toMatchObject({ refetchInterval: 30_000 })
  })
})
