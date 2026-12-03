/**
 * /operador: Próximo da fila, Iniciar lavagem, Em lavagem, Prontos e a busca por placa.
 * A API falsa guarda o estado e aplica a mesma regra da fila do backend depois de cada ação.
 */
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { renderizarEm, usuarioFalso } from '@/test/renderizar'
import { AGORA, atendimentoFalso, fixarRelogio, HOJE, servidorFalso } from '@/test/servidorFalso'

beforeEach(() => fixarRelogio())
afterEach(() => vi.useRealTimers())

const operador = usuarioFalso('operador', { id: 9, nome: 'Davi' })

/** Instante ISO `minutos` antes (negativo) ou depois do AGORA fixo. */
function em(minutos: number): string {
  return new Date(AGORA.getTime() + minutos * 60_000).toISOString().replace(/\.\d{3}Z$/, '+00:00')
}

function naFila(nome: string, placa: string, chegouHaMin: number, novo: boolean, extra = {}) {
  return atendimentoFalso({
    origem: 'balcao',
    nome_cliente: nome,
    placa,
    data_agendada: HOJE,
    horario_agendado: null,
    preco_centavos: null,
    status: 'aguardando',
    chegada_em: em(-chegouHaMin),
    cliente_novo: novo,
    ...extra,
  })
}

function lavando(nome: string, placa: string, haMin: number) {
  return naFila(nome, placa, haMin + 5, true, { status: 'em_lavagem', iniciado_em: em(-haMin) })
}

async function abrir() {
  renderizarEm('/operador')
  return screen.findByRole('region', { name: 'Próximo da fila' })
}

describe('Próximo da fila e Iniciar lavagem', () => {
  it('2 antigos e 3 novos: Iniciar lavagem segue novo, novo, antigo, novo, antigo (N=2)', async () => {
    const { estado, enviados } = servidorFalso({
      usuario: operador,
      vagas: 5,
      atendimentos: [
        naFila('Antigo1', 'AAA1111', 10, false),
        naFila('Antigo2', 'AAA2222', 9, false),
        naFila('Novo1', 'NNN1111', 8, true),
        naFila('Novo2', 'NNN2222', 7, true),
        naFila('Novo3', 'NNN3333', 6, true),
      ],
    })
    const usuario = userEvent.setup()
    const cartao = await abrir()

    expect(within(cartao).getByText('Novo1')).toBeInTheDocument()
    expect(within(cartao).getByText('Prioridade: primeira visita')).toBeInTheDocument()
    expect(within(cartao).getByText('Novo')).toBeInTheDocument()

    const esperado = [
      ['Novo1', 'Prioridade: primeira visita'],
      ['Novo2', 'Prioridade: primeira visita'],
      ['Antigo1', 'Vez dos clientes que já vieram'],
      ['Novo3', 'Prioridade: primeira visita'],
      ['Antigo2', 'Ordem de chegada'],
    ]
    for (const [i, [nome, motivo]] of esperado.entries()) {
      await within(cartao).findByText(nome!)
      expect(within(cartao).getByText(motivo!)).toBeInTheDocument()
      // Cada toque num minuto diferente: a sequência do dia é pela hora em que cada um começou.
      vi.setSystemTime(new Date(AGORA.getTime() + (i + 1) * 60_000))
      await usuario.click(within(cartao).getByRole('button', { name: 'Iniciar lavagem' }))
      expect(await screen.findByText(`Lavagem iniciada — ${nome} (${estado.atendimentos.find((a) => a.nome_cliente === nome)!.placa})`)).toBeInTheDocument()
    }

    expect(await within(cartao).findByText('Ninguém esperando')).toBeInTheDocument()
    expect(enviados('POST', '/fila/proximo')).toHaveLength(5)
    const ordemReal = [...estado.atendimentos]
      .sort((x, y) => (x.iniciado_em ?? '').localeCompare(y.iniciado_em ?? ''))
      .map((a) => a.nome_cliente)
    expect(ordemReal).toEqual(['Novo1', 'Novo2', 'Antigo1', 'Novo3', 'Antigo2'])
    expect(screen.getByRole('tab', { name: /Em lavagem/ })).toHaveTextContent('5 de 5')
  })

  it('"Desfazer" no aviso do Iniciar devolve o carro para a fila, na mesma posição', async () => {
    const { enviados } = servidorFalso({
      usuario: operador,
      atendimentos: [naFila('Primeira', 'PPP1111', 10, true), naFila('Segunda', 'SSS2222', 5, true)],
    })
    const usuario = userEvent.setup()
    const cartao = await abrir()

    await usuario.click(within(cartao).getByRole('button', { name: 'Iniciar lavagem' }))
    expect(await within(cartao).findByText('Segunda')).toBeInTheDocument()
    await usuario.click(await screen.findByRole('button', { name: 'Desfazer' }))

    expect(await screen.findByText('Início desfeito — Primeira voltou para a fila')).toBeInTheDocument()
    expect(enviados('PATCH', /\/status$/)).toEqual([{ status: 'aguardando', status_atual: 'em_lavagem' }])
    expect(await within(cartao).findByText('Primeira')).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: /Em lavagem/ })).toHaveTextContent('0 de 2')
  })

  it('com as vagas cheias, o botão fica desabilitado e diz o motivo', async () => {
    const { enviados } = servidorFalso({
      usuario: operador,
      atendimentos: [lavando('Um', 'UUU1111', 10), lavando('Dois', 'DDD2222', 5), naFila('Três', 'TTT3333', 2, true)],
    })
    const usuario = userEvent.setup()
    const cartao = await abrir()

    const botao = within(cartao).getByRole('button', { name: 'Iniciar lavagem' })
    expect(botao).toHaveAttribute('aria-disabled', 'true')
    expect(botao).toHaveAccessibleDescription('Todas as vagas estão ocupadas (2 de 2)')
    await usuario.click(botao)

    expect(enviados('POST', '/fila/proximo')).toEqual([])
    expect(screen.getByRole('tab', { name: /Em lavagem/ })).toHaveTextContent('2 de 2')
  })

  it('sem ninguém na fila: "Ninguém esperando", sem o botão', async () => {
    servidorFalso({ usuario: operador })
    const cartao = await abrir()

    expect(within(cartao).getByText('Ninguém esperando')).toBeInTheDocument()
    expect(within(cartao).queryByRole('button')).not.toBeInTheDocument()
  })

  it('a aba Fila mostra a ordem calculada com posição, selo e motivo', async () => {
    servidorFalso({
      usuario: operador,
      atendimentos: [naFila('Antiga', 'AAA1111', 10, false), naFila('Nova', 'NNN1111', 5, true)],
    })
    const usuario = userEvent.setup()
    await abrir()

    await usuario.click(screen.getByRole('tab', { name: /Fila/ }))
    const [primeiro, segundo] = within(screen.getByRole('list', { name: 'Fila na ordem de atendimento' })).getAllByRole('listitem')

    expect(primeiro).toHaveTextContent('Posição 1º')
    expect(primeiro).toHaveTextContent('Nova')
    expect(within(primeiro!).getByText('Novo')).toBeInTheDocument()
    expect(primeiro).toHaveTextContent('Prioridade: primeira visita')
    expect(segundo).toHaveTextContent('Posição 2º')
    expect(within(segundo!).getByText('Retorno')).toBeInTheDocument()
    expect(segundo).toHaveTextContent('Ordem de chegada')
    expect(screen.getByRole('tab', { name: /Fila/ })).toHaveTextContent('2')
  })
})

describe('Em lavagem e Prontos', () => {
  it('"Concluir" leva para Prontos e o "Desfazer" do aviso traz de volta', async () => {
    const { enviados } = servidorFalso({ usuario: operador, atendimentos: [lavando('Carlos', 'CCC1D23', 12)] })
    const usuario = userEvent.setup()
    await abrir()

    await usuario.click(screen.getByRole('tab', { name: /Em lavagem/ }))
    const lista = screen.getByRole('list', { name: 'Carros em lavagem' })
    expect(lista).toHaveTextContent('CCC1D23')
    expect(lista).toHaveTextContent('Lavando há 12 min')
    await usuario.click(within(lista).getByRole('button', { name: 'Concluir' }))

    expect(await screen.findByText('Pronto — Carlos (CCC1D23)')).toBeInTheDocument()
    expect(enviados('PATCH', /\/status$/)).toEqual([{ status: 'concluido', status_atual: 'em_lavagem' }])
    expect(await screen.findByText('Nenhum carro lavando (0 de 2 vagas)')).toBeInTheDocument()
    await usuario.click(screen.getByRole('tab', { name: /Prontos/ }))
    const prontos = screen.getByRole('list', { name: 'Carros prontos' })
    expect(prontos).toHaveTextContent('Carlos')
    expect(within(prontos).getByRole('button', { name: /Entregar/ })).toBeInTheDocument()

    await usuario.click(screen.getByRole('button', { name: 'Desfazer' }))

    expect(await screen.findByText('Conclusão desfeita — Carlos voltou para Em lavagem')).toBeInTheDocument()
    expect(enviados('PATCH', /\/status$/)[1]).toEqual({ status: 'em_lavagem', status_atual: 'concluido' })
    expect(await screen.findByText('Nenhum carro esperando retirada')).toBeInTheDocument()
    await usuario.click(screen.getByRole('tab', { name: /Em lavagem/ }))
    expect(screen.getByRole('list', { name: 'Carros em lavagem' })).toHaveTextContent('CCC1D23')
  })

  it('"Cancelar lavagem" pede confirmação num AlertDialog com a placa', async () => {
    const { enviados } = servidorFalso({ usuario: operador, atendimentos: [lavando('Carlos', 'CCC1D23', 3)] })
    const usuario = userEvent.setup()
    await abrir()
    await usuario.click(screen.getByRole('tab', { name: /Em lavagem/ }))

    await usuario.click(screen.getByRole('button', { name: 'Cancelar lavagem' }))
    const dialogo = screen.getByRole('alertdialog', { name: 'Cancelar a lavagem de Carlos?' })
    expect(dialogo).toHaveAccessibleDescription(/placa CCC1D23/)
    expect(within(dialogo).getByRole('button', { name: 'Voltar' })).toHaveFocus()
    await usuario.click(within(dialogo).getByRole('button', { name: 'Voltar' }))
    expect(enviados('PATCH', /\/status$/)).toEqual([])

    await usuario.click(screen.getByRole('button', { name: 'Cancelar lavagem' }))
    await usuario.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Cancelar lavagem' }))

    expect(await screen.findByText('Lavagem de Carlos cancelada')).toBeInTheDocument()
    expect(enviados('PATCH', /\/status$/)).toEqual([{ status: 'cancelado', status_atual: 'em_lavagem' }])
    expect(await screen.findByText('Nenhum carro lavando (0 de 2 vagas)')).toBeInTheDocument()
  })
})

describe('Buscar placa', () => {
  it('filtra enquanto digita, vai sozinha para a aba do carro e diz onde ele está', async () => {
    servidorFalso({
      usuario: operador,
      atendimentos: [
        atendimentoFalso({ nome_cliente: 'Agendada', placa: 'AGE1234', data_agendada: HOJE, preco_centavos: null }),
        naFila('Na Fila', 'FIL5678', 5, true),
        lavando('Lavando', 'LAV1D23', 4),
      ],
    })
    const usuario = userEvent.setup()
    await abrir()

    const campo = screen.getByRole('searchbox', { name: 'Buscar placa' })
    await usuario.type(campo, 'lav-1d')

    expect(campo).toHaveAccessibleDescription('Encontrado em: Em lavagem')
    // A aba aberta (Agenda do dia) não tinha o carro: a tela foi sozinha para Em lavagem.
    expect(screen.getByRole('tab', { name: /Em lavagem/ })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('list', { name: 'Carros em lavagem' })).toHaveTextContent('LAV1D23')
    // Os contadores passam a contar só o que combina com a placa.
    expect(screen.getByRole('tab', { name: /Fila/ })).toHaveAccessibleName('Fila 0 com essa placa')
    expect(screen.getByRole('tab', { name: /Em lavagem/ })).toHaveAccessibleName('Em lavagem 1 com essa placa')
    // O link também leva até a aba.
    await usuario.click(screen.getByRole('tab', { name: /Prontos/ }))
    expect(screen.getByText('Nenhum carro com LAV-1D nesta aba')).toBeInTheDocument()
    await usuario.click(screen.getByRole('button', { name: 'Em lavagem' }))
    expect(screen.getByRole('tab', { name: /Em lavagem/ })).toHaveAttribute('aria-selected', 'true')

    await usuario.clear(campo)
    await usuario.type(campo, 'zzz')
    expect(screen.getByText('Nenhum carro de hoje com essa placa.')).toBeInTheDocument()

    // "Limpar busca" zera o filtro e devolve o foco ao campo.
    await usuario.click(screen.getByRole('button', { name: 'Limpar busca' }))
    expect(campo).toHaveValue('')
    expect(campo).toHaveFocus()
    expect(screen.getByRole('list', { name: 'Carros em lavagem' })).toHaveTextContent('LAV1D23')

    await usuario.clear(campo)
    await usuario.type(campo, '1234')
    expect(screen.getByRole('tab', { name: /Agenda do dia/ })).toHaveAttribute('aria-selected', 'true')
    const agenda = screen.getByRole('list', { name: 'Agenda do dia' })
    expect(agenda).toHaveTextContent('Agendada')
    await waitFor(() => expect(campo).toHaveAccessibleDescription('Encontrado em: Agenda do dia'))
  })
})
