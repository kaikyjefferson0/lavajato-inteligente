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

describe('Agenda do dia', () => {
  it('lista por horário com nome, placa, modelo, serviço e o selo de status', async () => {
    servidorFalso({
      usuario: operador,
      atendimentos: [
        agendadoHoje({ nome_cliente: 'Ana Souza', placa: 'ABC1D23', modelo: 'Gol' }),
        agendadoHoje({ nome_cliente: 'Bia Lima', placa: 'BIA2B22', modelo: 'Uno', horario_agendado: '11:30', status: 'cancelado' }),
      ],
    })
    const lista = await abrir()

    const [ana, bia] = within(lista).getAllByRole('listitem')
    expect(ana).toHaveTextContent('10:00')
    expect(ana).toHaveTextContent('Ana Souza')
    expect(ana).toHaveTextContent('Gol· ABC1D23· Lavagem simples')
    expect(within(ana!).getByText('Agendado')).toBeInTheDocument()
    expect(within(ana!).getByRole('button', { name: 'Chegou' })).toBeInTheDocument()
    // Cancelado só mostra o selo, sem ações.
    expect(within(bia!).getByText('Cancelado')).toBeInTheDocument()
    expect(within(bia!).queryByRole('button')).not.toBeInTheDocument()
  })

  it('"Chegou" faz o check-in e o cliente aparece na Fila', async () => {
    const { enviados } = servidorFalso({ usuario: operador, atendimentos: [agendadoHoje({ id: 5, nome_cliente: 'Ana Souza' })] })
    const usuario = userEvent.setup()
    const lista = await abrir()

    await usuario.click(within(lista).getByRole('button', { name: 'Chegou' }))

    expect(await screen.findByText('Chegada registrada — Ana Souza')).toBeInTheDocument()
    // O botão tocado some; o foco vai para a lista, não para o <body>.
    await waitFor(() => expect(lista).toHaveFocus())
    expect(enviados('PATCH', '/atendimentos/5/status')).toEqual([{ status: 'aguardando', status_atual: 'agendado' }])
    expect(await within(lista).findByText('Na fila')).toBeInTheDocument()
    expect(within(lista).queryByRole('button', { name: 'Chegou' })).not.toBeInTheDocument()

    await usuario.click(screen.getByRole('tab', { name: /Fila/ }))
    const fila = screen.getByRole('list', { name: 'Fila por ordem de chegada' })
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
    await within(lista).findByText('Na fila')
    await usuario.click(await screen.findByRole('button', { name: 'Desfazer' }))

    expect(await screen.findByText('Chegada desfeita — Ana Souza voltou para a agenda')).toBeInTheDocument()
    expect(enviados('PATCH', '/atendimentos/21/status')).toEqual([
      { status: 'aguardando', status_atual: 'agendado' },
      { status: 'agendado', status_atual: 'aguardando' },
    ])
    expect(await within(lista).findByRole('button', { name: 'Chegou' })).toBeInTheDocument()
    expect(within(lista).getByText('Agendado')).toBeInTheDocument()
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
    expect(within(lista).getByText('Na fila')).toBeInTheDocument()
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

    expect(await within(lista).findByText('Não compareceu')).toBeInTheDocument()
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

    expect(await screen.findByText('Outra pessoa já mudou este atendimento. A lista foi atualizada.')).toBeInTheDocument()
    expect(await within(lista).findByText('Na fila')).toBeInTheDocument()
  })

  it('"Em lavagem" e "Prontos" ficam para os próximos PRs', async () => {
    servidorFalso({ usuario: operador })
    const usuario = userEvent.setup()
    renderizarEm('/operador')

    await usuario.click(await screen.findByRole('tab', { name: 'Em lavagem' }))
    expect(screen.getByText('Disponível em breve')).toBeInTheDocument()
    await usuario.click(screen.getByRole('tab', { name: 'Prontos' }))
    expect(screen.getByText('Disponível em breve')).toBeInTheDocument()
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
    const fila = await screen.findByRole('list', { name: 'Fila por ordem de chegada' })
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
