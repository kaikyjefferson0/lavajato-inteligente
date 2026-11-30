/**
 * Entrega do veículo: o Dialog do /operador (valor, forma de pagamento obrigatória, Desfazer e o
 * "Copiar mensagem" do balcão), o selo do pronto antigo e o cartão "Lavagem entregue" do /cliente.
 * A API falsa guarda o estado e responde como a real depois de cada ação. Relógio fixo: quarta,
 * 10/03/2027, 09:00 em Recife.
 */
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { FilaDoCliente } from '@/lib/agenda'
import { instalarFonteFalsa, ultimaFonte } from '@/test/fonteFalsa'
import { renderizarEm, usuarioFalso } from '@/test/renderizar'
import { AGORA, atendimentoFalso, fixarRelogio, HOJE, servidorFalso } from '@/test/servidorFalso'

beforeEach(() => fixarRelogio())
afterEach(() => vi.useRealTimers())

const operador = usuarioFalso('operador', { id: 9, nome: 'Davi' })

function em(minutos: number): string {
  return new Date(AGORA.getTime() + minutos * 60_000).toISOString().replace(/\.\d{3}Z$/, '+00:00')
}

function pronto(extra: Parameters<typeof atendimentoFalso>[0] = {}) {
  return atendimentoFalso({
    nome_cliente: 'Carlos',
    placa: 'CCC1D23',
    data_agendada: HOJE,
    status: 'concluido',
    cliente_novo: true,
    chegada_em: em(-50),
    iniciado_em: em(-40),
    concluido_em: em(-10),
    ...extra,
  })
}

async function abrirProntos() {
  const usuario = userEvent.setup()
  renderizarEm('/operador')
  await screen.findByRole('region', { name: 'Próximo da fila' })
  await usuario.click(screen.getByRole('tab', { name: /Prontos/ }))
  return { usuario, lista: screen.getByRole('list', { name: 'Carros prontos' }) }
}

describe('/operador: aba Prontos e o Dialog de entrega', () => {
  it('cada pronto mostra placa, modelo, serviço, há quanto tempo e o valor a cobrar', async () => {
    servidorFalso({ usuario: operador, atendimentos: [pronto()] })

    const { lista } = await abrirProntos()

    const [item] = within(lista).getAllByRole('listitem')
    expect(item).toHaveTextContent('CCC1D23')
    expect(item).toHaveTextContent('Gol · Lavagem simples · Carlos')
    expect(item).toHaveTextContent('Pronto há 10 min')
    expect(item).toHaveTextContent('Valor a cobrar')
    expect(item).toHaveTextContent('R$ 30,00')
    expect(within(item!).getByRole('button', { name: 'Entregar' })).toHaveAttribute('aria-haspopup', 'dialog')
  })

  it('a forma de pagamento é obrigatória: sem ela, nada é enviado e o foco vai para a escolha', async () => {
    const { enviados } = servidorFalso({ usuario: operador, atendimentos: [pronto()] })
    const { usuario, lista } = await abrirProntos()

    await usuario.click(within(lista).getByRole('button', { name: 'Entregar' }))
    const dialogo = await screen.findByRole('dialog', { name: 'Entregar CCC1D23' })
    expect(within(dialogo).getByText('Valor a cobrar').parentElement).toHaveTextContent('Valor a cobrar R$ 30,00')
    // A legenda diz que a escolha é obrigatória (não só o erro depois).
    const formas = within(dialogo).getByRole('group', { name: 'Forma de pagamento (obrigatória)' })
    expect(within(formas).getAllByRole('radio').map((r) => r.closest('label')!.textContent)).toEqual([
      'PIX',
      'Dinheiro',
      'Débito',
      'Crédito',
    ])
    expect(within(formas).getAllByRole('radio').some((r) => (r as HTMLInputElement).checked)).toBe(false)

    await usuario.click(within(dialogo).getByRole('button', { name: 'Confirmar entrega' }))

    expect(within(dialogo).getByText('Escolha a forma de pagamento')).toBeInTheDocument()
    expect(within(formas).getByRole('radio', { name: 'PIX' })).toHaveFocus()
    expect(enviados('PATCH', /\/status$/)).toEqual([])

    await usuario.click(within(formas).getByRole('radio', { name: 'Débito' }))
    expect(within(dialogo).queryByText('Escolha a forma de pagamento')).not.toBeInTheDocument()
    // O botão repete a escolha: a última olhada antes de confirmar.
    await usuario.click(within(dialogo).getByRole('button', { name: 'Confirmar entrega · Débito' }))

    expect(await screen.findByText('Entregue — Carlos (CCC1D23) · Débito')).toBeInTheDocument()
    expect(enviados('PATCH', /\/status$/)).toEqual([
      { status: 'entregue', status_atual: 'concluido', forma_pagamento: 'debito' },
    ])
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(await screen.findByText('Nenhum carro esperando retirada')).toBeInTheDocument()
  })

  it('a entrega pode ser feita só pelo teclado', async () => {
    const { enviados } = servidorFalso({ usuario: operador, atendimentos: [pronto()] })
    const { usuario, lista } = await abrirProntos()
    within(lista).getByRole('button', { name: 'Entregar' }).focus()

    await usuario.keyboard('{Enter}')
    const dialogo = await screen.findByRole('dialog', { name: 'Entregar CCC1D23' })
    // Ao abrir, o leitor de tela ouve o valor (descrição do Dialog) e o foco já está na escolha.
    expect(dialogo).toHaveAccessibleDescription('Carlos · Gol · Lavagem simples Valor a cobrar R$ 30,00')
    expect(within(dialogo).getByRole('radio', { name: 'PIX' })).toHaveFocus()
    // As setas trocam a escolha; Tab sai do grupo para o Confirmar.
    await usuario.keyboard('{ArrowRight}{ArrowLeft}')
    expect(within(dialogo).getByRole('radio', { name: 'PIX' })).toBeChecked()
    await usuario.tab()
    expect(within(dialogo).getByRole('button', { name: 'Confirmar entrega · PIX' })).toHaveFocus()
    await usuario.keyboard('{Enter}')

    expect(await screen.findByText('Entregue — Carlos (CCC1D23) · PIX')).toBeInTheDocument()
    expect(enviados('PATCH', /\/status$/)[0]).toMatchObject({ forma_pagamento: 'pix' })
  })

  it('o "Desfazer" do aviso devolve o carro para Prontos', async () => {
    const { enviados, estado } = servidorFalso({ usuario: operador, atendimentos: [pronto()] })
    const { usuario, lista } = await abrirProntos()
    await usuario.click(within(lista).getByRole('button', { name: 'Entregar' }))
    const dialogo = await screen.findByRole('dialog')
    await usuario.click(within(dialogo).getByRole('radio', { name: 'PIX' }))
    await usuario.click(within(dialogo).getByRole('button', { name: /^Confirmar entrega/ }))
    await screen.findByText('Entregue — Carlos (CCC1D23) · PIX')
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

    await usuario.click(screen.getByRole('button', { name: 'Desfazer' }))

    expect(await screen.findByText('Entrega desfeita — Carlos voltou para Prontos')).toBeInTheDocument()
    expect(enviados('PATCH', /\/status$/)[1]).toEqual({ status: 'concluido', status_atual: 'entregue' })
    expect(estado.atendimentos[0]).toMatchObject({ status: 'concluido', entregue_em: null, forma_pagamento: null })
    const devolvido = await screen.findByRole('list', { name: 'Carros prontos' })
    expect(devolvido).toHaveTextContent('CCC1D23')
  })

  it('balcão: depois de entregar, o Dialog mostra o agradecimento e o "Copiar mensagem"', async () => {
    servidorFalso({
      usuario: operador,
      atendimentos: [pronto({ origem: 'balcao', horario_agendado: null, preco_centavos: null })],
    })
    const { usuario, lista } = await abrirProntos()
    await usuario.click(within(lista).getByRole('button', { name: 'Entregar' }))
    const dialogo = await screen.findByRole('dialog')
    await usuario.click(within(dialogo).getByRole('radio', { name: 'Dinheiro' }))
    await usuario.click(within(dialogo).getByRole('button', { name: /^Confirmar entrega/ }))

    const entregue = await screen.findByRole('dialog', { name: 'Entregue — CCC1D23' })
    // O botão focado sumiu com o formulário: o foco vai para o "Copiar mensagem".
    await waitFor(() => expect(within(entregue).getByRole('button', { name: 'Copiar mensagem' })).toHaveFocus())
    // Sem consentimento do WhatsApp, não há o atalho para abrir a conversa (seção 5.1).
    expect(within(entregue).queryByRole('link', { name: /Abrir no WhatsApp/ })).not.toBeInTheDocument()
    const texto = within(entregue).getByText(/Obrigado pela preferência/)
    expect(texto).toHaveClass('whitespace-pre-line')
    expect(texto).toHaveTextContent('Olá, Carlos!')
    expect(texto).toHaveTextContent('Chegada: 10/03/2027 - 08:10')
    expect(texto).toHaveTextContent('Entrega: 10/03/2027 - 09:00')
    // Nada de valor nem forma de pagamento no agradecimento.
    expect(texto.textContent).not.toMatch(/R\$|Dinheiro|dinheiro/)

    await usuario.click(within(entregue).getByRole('button', { name: 'Copiar mensagem' }))

    // O próprio botão confirma e uma região avisa o leitor de tela; sem toast, que empurraria o
    // aviso da entrega (o que tem Desfazer).
    expect(await within(entregue).findByRole('button', { name: 'Mensagem copiada' })).toBeInTheDocument()
    expect(within(entregue).getByRole('status')).toHaveTextContent('Mensagem copiada')
    expect(screen.getByText('Entregue — Carlos (CCC1D23) · Dinheiro')).toBeInTheDocument()
    expect(await navigator.clipboard.readText()).toBe(texto.textContent)

    await usuario.click(within(entregue).getByRole('button', { name: 'Voltar para Prontos' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })

  it('balcão com celular e consentimento: "Abrir no WhatsApp" com o texto pronto vem primeiro', async () => {
    servidorFalso({
      usuario: operador,
      atendimentos: [
        pronto({ origem: 'balcao', horario_agendado: null, celular: '+5581977776666', whatsapp_consentimento: true }),
      ],
    })
    const { usuario, lista } = await abrirProntos()
    expect(within(lista).getByText('Balcão')).toBeInTheDocument()
    await usuario.click(within(lista).getByRole('button', { name: 'Entregar' }))
    const dialogo = await screen.findByRole('dialog')
    await usuario.click(within(dialogo).getByRole('radio', { name: 'PIX' }))
    await usuario.click(within(dialogo).getByRole('button', { name: /^Confirmar entrega/ }))

    const entregue = await screen.findByRole('dialog', { name: 'Entregue — CCC1D23' })
    const link = within(entregue).getByRole('link', { name: 'Abrir no WhatsApp (abre em outra aba)' })
    await waitFor(() => expect(link).toHaveFocus())
    const texto = within(entregue).getByText(/Obrigado pela preferência/).textContent!
    expect(link).toHaveAttribute('href', `https://wa.me/5581977776666?text=${encodeURIComponent(texto)}`)
    expect(link).toHaveAttribute('target', '_blank')
    expect(within(entregue).getByRole('button', { name: 'Copiar mensagem' })).toBeInTheDocument()
  })

  it('pronto de outro dia ganha o selo com texto: "Pronto desde ontem" ou "Pronto desde 08/03"', async () => {
    servidorFalso({
      usuario: operador,
      atendimentos: [
        pronto({ id: 1, placa: 'HOJ1E00', concluido_em: em(-30) }),
        pronto({ id: 2, placa: 'ONT1E00', concluido_em: '2027-03-09T20:00:00+00:00' }),
        pronto({ id: 3, placa: 'ANT1E00', concluido_em: '2027-03-08T15:00:00+00:00' }),
      ],
    })

    const { lista } = await abrirProntos()

    const porPlaca = (placa: string) =>
      within(lista)
        .getAllByRole('listitem')
        .find((li) => li.textContent?.includes(placa))!
    expect(porPlaca('HOJ1E00')).not.toHaveTextContent(/Pronto desde/)
    expect(porPlaca('ONT1E00')).toHaveTextContent('Pronto desde ontem')
    expect(porPlaca('ANT1E00')).toHaveTextContent('Pronto desde 08/03')
    expect(screen.getByRole('tab', { name: /Prontos/ })).toHaveTextContent('3')
    // Quem espera há mais tempo vem primeiro (a API manda o mais recente primeiro).
    const ordem = within(lista)
      .getAllByRole('listitem')
      .map((li) => ['ANT1E00', 'ONT1E00', 'HOJ1E00'].find((p) => li.textContent?.includes(p)))
    expect(ordem).toEqual(['ANT1E00', 'ONT1E00', 'HOJ1E00'])
  })
})

describe('/cliente: depois da entrega', () => {
  beforeEach(() => instalarFonteFalsa())

  /** O operador age na mesma API falsa (o estado é um só), como faria em outra aba. */
  async function comoOperador<T>(servidor: ReturnType<typeof servidorFalso>, acao: () => Promise<T>): Promise<T> {
    const cliente = servidor.estado.usuario
    servidor.estado.usuario = operador
    try {
      return await acao()
    } finally {
      servidor.estado.usuario = cliente
    }
  }

  async function abrir() {
    const servidor = servidorFalso({ atendimentos: [pronto({ id: 50, nome_cliente: 'Ana Lima', placa: 'ABC1D23' })] })
    renderizarEm('/cliente')
    await screen.findByText('Seu carro está pronto para retirada')
    const fila = await servidor.consultar<FilaDoCliente>('/fila')
    ultimaFonte().emitir('estado', { fila, mensagens: [] })
    return servidor
  }

  async function avisar(servidor: ReturnType<typeof servidorFalso>, evento: 'mensagem' | 'mensagem_retirada') {
    const ultima = servidor.estado.mensagens.at(-1)!
    ultimaFonte().emitir(evento, ultima)
    ultimaFonte().emitir('fila', await servidor.consultar<FilaDoCliente>('/fila'))
  }

  it('mostra "Lavagem entregue" com o agradecimento, o chat e "Agendar nova lavagem"', async () => {
    const servidor = await abrir()
    const usuario = userEvent.setup()

    await comoOperador(servidor, () =>
      fetch('/api/v1/atendimentos/50/status', {
        method: 'PATCH',
        body: JSON.stringify({ status: 'entregue', status_atual: 'concluido', forma_pagamento: 'pix' }),
      }),
    )
    await avisar(servidor, 'mensagem')

    const cartao = await screen.findByRole('article', { name: 'Lavagem entregue' })
    expect(cartao).toHaveTextContent('Gol · ABC1D23 · entregue hoje às 09:00.')
    // O comprovante fica no cartão (o agradecimento nunca fala de dinheiro).
    expect(cartao).toHaveTextContent('Lavagem simples · R$ 30,00 · pago no PIX')
    const agradecimento = within(cartao).getByText(/Obrigado pela preferência/)
    expect(agradecimento).toHaveTextContent('Olá, Ana Lima!')
    expect(agradecimento).toHaveClass('whitespace-pre-line')
    const chat = screen.getByRole('log', { name: 'Mensagens' })
    expect(within(chat).getByText(/Obrigado pela preferência/)).toBeInTheDocument()

    await usuario.click(within(cartao).getByRole('button', { name: 'Agendar nova lavagem' }))

    expect(await screen.findByRole('heading', { level: 1, name: 'Agendar lavagem' })).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'Confirmar agendamento' })).toBeInTheDocument()
    // O carro da última lavagem já vem preenchido.
    expect(screen.getByLabelText('Placa')).toHaveValue('ABC1D23')
  })

  it('o operador desfez a entrega: volta o "pronto" e o agradecimento aparece como cancelado', async () => {
    const servidor = await abrir()
    const patch = (corpo: object) =>
      comoOperador(servidor, () =>
        fetch('/api/v1/atendimentos/50/status', { method: 'PATCH', body: JSON.stringify(corpo) }),
      )
    await patch({ status: 'entregue', status_atual: 'concluido', forma_pagamento: 'credito' })
    await avisar(servidor, 'mensagem')
    await screen.findByRole('article', { name: 'Lavagem entregue' })

    await patch({ status: 'concluido', status_atual: 'entregue' })
    await avisar(servidor, 'mensagem_retirada')

    expect(await screen.findByText('Seu carro está pronto para retirada')).toBeInTheDocument()
    expect(screen.queryByRole('article', { name: 'Lavagem entregue' })).not.toBeInTheDocument()
    const chat = screen.getByRole('log', { name: 'Mensagens' })
    expect(await within(chat).findByText('Esta mensagem foi cancelada pelo lava-jato.')).toBeInTheDocument()
    expect(within(chat).queryByText(/Obrigado pela preferência/)).not.toBeInTheDocument()
  })
})
