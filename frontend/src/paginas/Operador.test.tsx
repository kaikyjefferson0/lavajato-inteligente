import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { renderizarEm, usuarioFalso } from '@/test/renderizar'
import { atendimentoFalso, fixarRelogio, HOJE, servidorFalso } from '@/test/servidorFalso'

beforeEach(() => fixarRelogio())
afterEach(() => vi.useRealTimers())

const operador = usuarioFalso('operador', { id: 9, nome: 'Davi' })

function agendadoHoje(extra: Parameters<typeof atendimentoFalso>[0] = {}) {
  return atendimentoFalso({ data_agendada: HOJE, horario_agendado: '10:00', preco_centavos: null, ...extra })
}

async function abrir() {
  renderizarEm('/operador')
  return screen.findByRole('list', { name: 'Agenda do dia' })
}

function resumoJaPassaram() {
  return screen.getByText((_, el) => el?.tagName === 'SUMMARY')
}

/** Abre a seção recolhida "Já passaram (n)" e devolve a lista dela. */
async function jaPassaram(usuario: ReturnType<typeof userEvent.setup>, n: number) {
  await waitFor(() => expect(resumoJaPassaram()).toHaveTextContent(`Já passaram (${n})`))
  const resumo = resumoJaPassaram()
  if (!resumo.closest('details')!.open) await usuario.click(resumo)
  return screen.getByRole('list', { name: 'Já passaram' })
}

describe('Agenda do dia', () => {
  it('lista por horário com nome, placa, modelo, serviço e o selo de status', async () => {
    servidorFalso({
      usuario: operador,
      atendimentos: [
        agendadoHoje({ nome_cliente: 'Ana Souza', placa: 'ABC1D23', modelo: 'Gol' }),
        agendadoHoje({ nome_cliente: 'Bia Lima', placa: 'BIA2B22', modelo: 'Uno', horario_agendado: '11:30', status: 'cancelado' }),
      ],
    })
    const usuario = userEvent.setup()
    const lista = await abrir()

    // Na lista de cima, só quem falta chegar.
    const [ana, outro] = within(lista).getAllByRole('listitem')
    expect(outro).toBeUndefined()
    expect(ana).toHaveTextContent('10:00')
    expect(ana).toHaveTextContent('Ana Souza')
    expect(ana).toHaveTextContent('Gol · ABC1D23 · Lavagem simples')
    expect(within(ana!).getByText('Agendado')).toBeInTheDocument()
    expect(within(ana!).getByRole('button', { name: 'Chegou' })).toBeInTheDocument()
    // Cancelado vai para "Já passaram", recolhido no fim, só com o selo e sem ações.
    expect(resumoJaPassaram()).toHaveTextContent('Já passaram (1)')
    expect(resumoJaPassaram().closest('details')).not.toHaveAttribute('open')
    const passaram = await jaPassaram(usuario, 1)
    expect(passaram.closest('details')).toHaveAttribute('open')
    const [bia] = within(passaram).getAllByRole('listitem')
    expect(bia).toHaveTextContent('11:30')
    expect(bia).toHaveTextContent('Bia Lima')
    expect(within(bia!).getByText('Cancelado')).toBeInTheDocument()
    expect(within(bia!).queryByRole('button')).not.toBeInTheDocument()
  })

  it('"Chegou" faz o check-in e o cliente aparece na Fila', async () => {
    const { enviados } = servidorFalso({ usuario: operador, atendimentos: [agendadoHoje({ id: 5, nome_cliente: 'Ana Souza' })] })
    const usuario = userEvent.setup()
    const lista = await abrir()

    await usuario.click(within(lista).getByRole('button', { name: 'Chegou' }))

    expect(await screen.findByText('Chegada registrada — Ana Souza')).toBeInTheDocument()
    expect(enviados('PATCH', '/atendimentos/5/status')).toEqual([{ status: 'aguardando', status_atual: 'agendado' }])
    // Ninguém mais para chegar: Ana vai para "Já passaram" e o foco vai para o resumo, não para o <body>.
    expect(await screen.findByText('Ninguém para chegar')).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Agenda do dia' })).not.toBeInTheDocument()
    await waitFor(() => expect(resumoJaPassaram()).toHaveFocus())
    const passaram = await jaPassaram(usuario, 1)
    expect(within(passaram).getByText('Na fila')).toBeInTheDocument()
    expect(within(passaram).queryByRole('button', { name: 'Chegou' })).not.toBeInTheDocument()
    expect(screen.getByRole('tab', { name: /Agenda do dia/ })).toHaveAccessibleName('Agenda do dia 0 para chegar')

    await usuario.click(screen.getByRole('tab', { name: /Fila/ }))
    const fila = screen.getByRole('list', { name: 'Fila na ordem de atendimento' })
    expect(within(fila).getByText('Ana Souza')).toBeInTheDocument()
    expect(within(fila).getByText('Posição')).toBeInTheDocument()
    expect(within(fila).getByText('Novo')).toBeInTheDocument()
    expect(within(fila).getByText('09:00')).toBeInTheDocument()
  })

  it('depois do "Chegou", o foco vai para o "Chegou" do próximo cliente', async () => {
    servidorFalso({
      usuario: operador,
      atendimentos: [
        agendadoHoje({ id: 11, nome_cliente: 'Ana Souza', placa: 'AAA1111' }),
        agendadoHoje({ id: 12, nome_cliente: 'Bia Lima', placa: 'BBB2222', horario_agendado: '10:30' }),
      ],
    })
    const usuario = userEvent.setup()
    const lista = await abrir()

    await usuario.click(within(lista).getAllByRole('button', { name: 'Chegou' })[0]!)

    await screen.findByText('Chegada registrada — Ana Souza')
    await waitFor(() => expect(within(lista).getByRole('button', { name: 'Chegou' })).toHaveFocus())
    expect(document.activeElement).toHaveAccessibleDescription('Bia Lima, 10:30')
  })

  it('"Desfazer" no aviso da chegada chama a API e o cliente volta para a agenda', async () => {
    const { enviados } = servidorFalso({ usuario: operador, atendimentos: [agendadoHoje({ id: 21, nome_cliente: 'Ana Souza' })] })
    const usuario = userEvent.setup()
    const lista = await abrir()

    await usuario.click(within(lista).getByRole('button', { name: 'Chegou' }))
    expect(within(await jaPassaram(usuario, 1)).getByText('Na fila')).toBeInTheDocument()
    await usuario.click(await screen.findByRole('button', { name: 'Desfazer' }))

    expect(await screen.findByText('Chegada desfeita — Ana Souza voltou para a agenda')).toBeInTheDocument()
    expect(enviados('PATCH', '/atendimentos/21/status')).toEqual([
      { status: 'aguardando', status_atual: 'agendado' },
      { status: 'agendado', status_atual: 'aguardando' },
    ])
    // Volta para a lista de quem falta chegar, e "Já passaram" some.
    const deVolta = await screen.findByRole('list', { name: 'Agenda do dia' })
    expect(within(deVolta).getByRole('button', { name: 'Chegou' })).toBeInTheDocument()
    expect(within(deVolta).getByText('Agendado')).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Já passaram' })).not.toBeInTheDocument()
    await usuario.click(screen.getByRole('tab', { name: /Fila/ }))
    expect(screen.getByText('Ninguém na fila')).toBeInTheDocument()
  })

  it('se já não dá para desfazer (409), explica no aviso', async () => {
    const { estado } = servidorFalso({ usuario: operador, atendimentos: [agendadoHoje({ id: 22, nome_cliente: 'Ana Souza' })] })
    const usuario = userEvent.setup()
    const lista = await abrir()

    await usuario.click(within(lista).getByRole('button', { name: 'Chegou' }))
    const desfazer = await screen.findByRole('button', { name: 'Desfazer' })
    // O check-in "ficou velho" no servidor (mais de 2 minutos).
    estado.atendimentos[0]!.chegada_em = '2027-03-10T11:50:00+00:00'
    await usuario.click(desfazer)

    expect(await screen.findByText('Não dá mais para desfazer: já passaram 2 minutos desde a chegada')).toBeInTheDocument()
    expect(within(await jaPassaram(usuario, 1)).getByText('Na fila')).toBeInTheDocument()
  })

  it('"Não compareceu" só aparece a partir do horário marcado', async () => {
    servidorFalso({
      usuario: operador,
      atendimentos: [
        agendadoHoje({ nome_cliente: 'Já passou', horario_agendado: '08:30', placa: 'AAA1111' }),
        agendadoHoje({ nome_cliente: 'Agora', horario_agendado: '09:00', placa: 'BBB2222' }),
        agendadoHoje({ nome_cliente: 'Mais tarde', horario_agendado: '10:00', placa: 'CCC3333' }),
      ],
    })
    const lista = await abrir()

    const [passou, agora, depois] = within(lista).getAllByRole('listitem')
    expect(within(passou!).getByRole('button', { name: 'Não compareceu' })).toBeInTheDocument()
    expect(within(agora!).getByRole('button', { name: 'Não compareceu' })).toBeInTheDocument()
    expect(within(depois!).queryByRole('button', { name: 'Não compareceu' })).not.toBeInTheDocument()
    // Cada botão diz de quem é: o nome e a hora entram na descrição.
    expect(within(depois!).getByRole('button', { name: 'Chegou' })).toHaveAccessibleDescription('Mais tarde, 10:00')
  })

  it('"Não compareceu" pede confirmação num AlertDialog com a placa', async () => {
    const { enviados } = servidorFalso({
      usuario: operador,
      atendimentos: [agendadoHoje({ id: 6, nome_cliente: 'Ana Souza', horario_agendado: '08:30' })],
    })
    const usuario = userEvent.setup()
    const lista = await abrir()

    await usuario.click(within(lista).getByRole('button', { name: 'Não compareceu' }))
    const dialogo = screen.getByRole('alertdialog', { name: 'Ana Souza não compareceu?' })
    expect(dialogo).toHaveAccessibleDescription(/placa ABC1D23/)
    // O foco começa em "Voltar", não na ação destrutiva.
    expect(within(dialogo).getByRole('button', { name: 'Voltar' })).toHaveFocus()
    await usuario.click(within(dialogo).getByRole('button', { name: 'Voltar' }))
    expect(enviados('PATCH', '/atendimentos/6/status')).toEqual([])

    await usuario.click(within(lista).getByRole('button', { name: 'Não compareceu' }))
    await usuario.click(screen.getByRole('button', { name: 'Marcar não compareceu' }))

    expect(within(await jaPassaram(usuario, 1)).getByText('Não compareceu')).toBeInTheDocument()
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    expect(enviados('PATCH', '/atendimentos/6/status')).toEqual([{ status: 'nao_compareceu', status_atual: 'agendado' }])
  })

  it('se outro operador mexeu antes, explica em linguagem simples e atualiza a lista', async () => {
    const { estado } = servidorFalso({ usuario: operador, atendimentos: [agendadoHoje({ id: 7, nome_cliente: 'Ana Souza' })] })
    const usuario = userEvent.setup()
    const lista = await abrir()

    // Na outra tela, alguém já fez o check-in.
    estado.atendimentos[0]!.status = 'aguardando'
    await usuario.click(within(lista).getByRole('button', { name: 'Chegou' }))

    expect(await screen.findByText('Outra pessoa já mexeu neste atendimento. A tela já mostra como ficou.')).toBeInTheDocument()
    expect(within(await jaPassaram(usuario, 1)).getByText('Na fila')).toBeInTheDocument()
  })

  it('o contador conta só quem falta chegar; "Já passaram" junta quem chegou, faltou e cancelou', async () => {
    servidorFalso({
      usuario: operador,
      atendimentos: [
        agendadoHoje({ nome_cliente: 'Falta', placa: 'AAA1111', horario_agendado: '11:00' }),
        agendadoHoje({ nome_cliente: 'Chegou cedo', placa: 'BBB2222', horario_agendado: '08:00', status: 'aguardando' }),
        agendadoHoje({ nome_cliente: 'Faltou', placa: 'CCC3333', horario_agendado: '08:30', status: 'nao_compareceu' }),
        agendadoHoje({ nome_cliente: 'Cancelou', placa: 'DDD4444', horario_agendado: '10:30', status: 'cancelado' }),
      ],
    })
    const usuario = userEvent.setup()
    const lista = await abrir()

    expect(screen.getByRole('tab', { name: /Agenda do dia/ })).toHaveAccessibleName('Agenda do dia 1 para chegar')
    const [unico, outro] = within(lista).getAllByRole('listitem')
    expect(unico).toHaveTextContent('Falta')
    expect(outro).toBeUndefined()
    const passaram = await jaPassaram(usuario, 3)
    const [chegou, faltou, cancelou] = within(passaram).getAllByRole('listitem')
    expect(chegou).toHaveTextContent('Chegou cedo')
    expect(within(chegou!).getByText('Na fila')).toBeInTheDocument()
    expect(within(faltou!).getByText('Não compareceu')).toBeInTheDocument()
    expect(within(cancelou!).getByText('Cancelado')).toBeInTheDocument()
    // O próprio resumo recolhe de novo.
    await usuario.click(resumoJaPassaram())
    expect(passaram.closest('details')).not.toHaveAttribute('open')
  })

  it('com a busca, "Já passaram" abre sozinho para mostrar o carro', async () => {
    servidorFalso({
      usuario: operador,
      atendimentos: [
        agendadoHoje({ nome_cliente: 'Falta', placa: 'AAA1111' }),
        agendadoHoje({ nome_cliente: 'Cancelou', placa: 'DDD4444', horario_agendado: '10:30', status: 'cancelado' }),
      ],
    })
    const usuario = userEvent.setup()
    await abrir()

    await usuario.type(screen.getByRole('searchbox', { name: 'Buscar placa' }), 'DDD4')

    expect(screen.getByRole('tab', { name: /Agenda do dia/ })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByText('Ninguém para chegar')).toBeInTheDocument()
    const passaram = screen.getByRole('list', { name: 'Já passaram' })
    expect(passaram.closest('details')).toHaveAttribute('open')
    expect(within(passaram).getByText('Cancelou')).toBeInTheDocument()
  })
})

describe('Aba inicial', () => {
  it('abre na Agenda do dia quando alguém agendado ainda vai chegar', async () => {
    servidorFalso({ usuario: operador, atendimentos: [agendadoHoje({ nome_cliente: 'Ana Souza' })] })
    await abrir()

    expect(screen.getByRole('tab', { name: /Agenda do dia/ })).toHaveAttribute('aria-selected', 'true')
  })

  it('abre na Fila quando ninguém agendado falta chegar, e não muda sozinha depois', async () => {
    servidorFalso({
      usuario: operador,
      atendimentos: [agendadoHoje({ nome_cliente: 'Já veio', status: 'cancelado' })],
    })
    renderizarEm('/operador')

    expect(await screen.findByText('Ninguém na fila')).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: /^Fila/ })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('tab', { name: /Agenda do dia/ })).toHaveAccessibleName('Agenda do dia 0 para chegar')
  })

  it('depois de aberta, a aba não muda sozinha quando o último cliente chega', async () => {
    servidorFalso({ usuario: operador, atendimentos: [agendadoHoje({ nome_cliente: 'Ana Souza' })] })
    const usuario = userEvent.setup()
    const lista = await abrir()

    await usuario.click(within(lista).getByRole('button', { name: 'Chegou' }))

    expect(await screen.findByText('Ninguém para chegar')).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: /Agenda do dia/ })).toHaveAttribute('aria-selected', 'true')
  })
})

describe('Cliente no balcão', () => {
  it('"Cancelar" fecha o Dialog e devolve o foco ao botão que abriu', async () => {
    servidorFalso({ usuario: operador })
    const usuario = userEvent.setup()
    renderizarEm('/operador')

    const abrirBalcao = await screen.findByRole('button', { name: 'Cliente no balcão' })
    await usuario.click(abrirBalcao)
    await usuario.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancelar' }))

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    await waitFor(() => expect(abrirBalcao).toHaveFocus())
  })

  it('abre o Dialog, valida, cadastra sem consentimento por padrão e mostra na Fila', async () => {
    const { enviados } = servidorFalso({ usuario: operador })
    const usuario = userEvent.setup()
    renderizarEm('/operador')

    await usuario.click(await screen.findByRole('button', { name: 'Cliente no balcão' }))
    const dialogo = screen.getByRole('dialog', { name: 'Cliente no balcão' })
    // D16: o operador não vê o preço ao escolher a lavagem.
    expect(within(dialogo).queryByText(/R\$/)).not.toBeInTheDocument()
    const caixa = within(dialogo).getByRole('checkbox', { name: 'Cliente autorizou receber avisos pelo WhatsApp' })
    expect(caixa).not.toBeChecked()

    await usuario.click(within(dialogo).getByRole('button', { name: 'Colocar na fila' }))
    expect(within(dialogo).getByLabelText('Nome')).toHaveFocus()
    expect(within(dialogo).getByText('Escolha o tipo de lavagem')).toBeInTheDocument()
    expect(enviados('POST', '/atendimentos')).toEqual([])

    await usuario.type(within(dialogo).getByLabelText('Nome'), 'Carlos Balcão')
    await usuario.type(within(dialogo).getByLabelText('Placa'), 'xyz-9876')
    await usuario.type(within(dialogo).getByLabelText('Modelo'), 'Uno')
    await usuario.click(within(dialogo).getByRole('radio', { name: /Lavagem completa/ }))
    await usuario.click(within(dialogo).getByRole('button', { name: 'Colocar na fila' }))

    expect(await screen.findByText('Carlos Balcão entrou na fila')).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(enviados('POST', '/atendimentos')).toEqual([
      { nome: 'Carlos Balcão', placa: 'XYZ9876', modelo: 'Uno', servico_id: 2, consentimento_whatsapp: false },
    ])
    const fila = await screen.findByRole('list', { name: 'Fila na ordem de atendimento' })
    expect(within(fila).getByText('Carlos Balcão')).toBeInTheDocument()
    expect(within(fila).getByText('Balcão')).toBeInTheDocument()
  })

  it('consentimento marcado sem celular pede o celular; com celular, envia os dois', async () => {
    const { enviados } = servidorFalso({ usuario: operador })
    const usuario = userEvent.setup()
    renderizarEm('/operador')

    await usuario.click(await screen.findByRole('button', { name: 'Cliente no balcão' }))
    const dialogo = screen.getByRole('dialog')
    await usuario.type(within(dialogo).getByLabelText('Nome'), 'Carlos')
    await usuario.type(within(dialogo).getByLabelText('Placa'), 'XYZ9876')
    await usuario.type(within(dialogo).getByLabelText('Modelo'), 'Uno')
    await usuario.click(within(dialogo).getByRole('radio', { name: /Lavagem simples/ }))
    await usuario.click(within(dialogo).getByRole('checkbox', { name: 'Cliente autorizou receber avisos pelo WhatsApp' }))
    await usuario.click(within(dialogo).getByRole('button', { name: 'Colocar na fila' }))

    const celular = within(dialogo).getByLabelText('Celular (opcional)')
    expect(celular).toHaveFocus()
    expect(celular).toHaveAccessibleDescription(/Informe o celular para enviar os avisos/)
    expect(enviados('POST', '/atendimentos')).toEqual([])

    await usuario.type(celular, '81988887777')
    await usuario.click(within(dialogo).getByRole('button', { name: 'Colocar na fila' }))

    expect(await screen.findByText('Carlos entrou na fila')).toBeInTheDocument()
    expect(enviados('POST', '/atendimentos')[0]).toMatchObject({ celular: '81988887777', consentimento_whatsapp: true })
  })
})
