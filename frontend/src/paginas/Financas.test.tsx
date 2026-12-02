/**
 * Aba Finanças do /admin (GET /relatorios) e o cartão "Prioridade da fila" das Configurações.
 * Relógio fixo: quarta, 10/03/2027, 09:00 em Recife (12:00 UTC).
 */
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { respostaJson, renderizarEm, usuarioFalso } from '@/test/renderizar'
import { fixarRelogio, relatorioFalso, servidorFalso } from '@/test/servidorFalso'
import type { Periodo, Relatorio } from '@/lib/relatorios'

beforeEach(() => fixarRelogio())
afterEach(() => vi.useRealTimers())

const admin = usuarioFalso('admin', { id: 7, nome: 'Dona' })

/** Um período com 3 entregas: R$ 30 + R$ 50 no dia 10 e R$ 80 no dia 09. */
function comMovimento(periodo: Periodo): Relatorio {
  const base = relatorioFalso(periodo)
  return relatorioFalso(periodo, {
    totais: { faturamento_centavos: 16000, atendimentos: 3, ticket_medio_centavos: 5333 },
    por_dia: base.por_dia.map((d) =>
      d.data === '2027-03-10'
        ? { ...d, faturamento_centavos: 8000, atendimentos: 2 }
        : d.data === '2027-03-09'
          ? { ...d, faturamento_centavos: 8000, atendimentos: 1 }
          : d,
    ),
    por_tipo: [
      { servico_id: 3, nome: 'Lavagem completa com cera', atendimentos: 1, faturamento_centavos: 8000 },
      { servico_id: 2, nome: 'Lavagem completa', atendimentos: 1, faturamento_centavos: 5000 },
      { servico_id: 1, nome: 'Lavagem simples', atendimentos: 1, faturamento_centavos: 3000 },
    ],
    por_forma: [
      { forma: 'pix', atendimentos: 2, faturamento_centavos: 11000 },
      { forma: 'dinheiro', atendimentos: 0, faturamento_centavos: 0 },
      { forma: 'debito', atendimentos: 0, faturamento_centavos: 0 },
      { forma: 'credito', atendimentos: 1, faturamento_centavos: 5000 },
    ],
    tempos_min: {
      espera: { media: 12, mediana: 10 },
      lavagem: { media: 45, mediana: 40 },
      permanencia: { media: 340, mediana: 65 },
    },
    por_operador: [{ usuario_id: 9, nome: 'Davi', iniciados: 3, concluidos: 2 }],
  })
}

async function abrirFinancas() {
  renderizarEm('/admin')
  await userEvent.setup().click(await screen.findByRole('tab', { name: 'Finanças' }))
  return screen.findByRole('region', { name: 'Finanças' })
}

/** Os períodos pedidos à API, na ordem. */
function periodosPedidos(fetchFalso: ReturnType<typeof servidorFalso>['fetchFalso']): string[] {
  return fetchFalso.mock.calls
    .map(([entrada]) => new URL(String(entrada), 'http://teste'))
    .filter((url) => url.pathname === '/api/v1/relatorios')
    .map((url) => `${url.searchParams.get('de')}..${url.searchParams.get('ate')}`)
}

describe('/admin: Finanças', () => {
  it('abre em Hoje, com os números em R$ e os tempos com a mediana em destaque', async () => {
    const { fetchFalso } = servidorFalso({ usuario: admin, relatorio: comMovimento })
    const aba = await abrirFinancas()

    expect(await within(aba).findByText('R$ 160,00')).toBeInTheDocument()
    expect(periodosPedidos(fetchFalso)).toEqual(['2027-03-10..2027-03-10'])
    expect(within(aba).getByRole('radio', { name: 'Hoje' })).toBeChecked()
    expect(within(aba).getByRole('status')).toHaveTextContent('10/03/2027')

    // Cartões: faturamento, atendimentos e ticket médio.
    const termos = within(aba).getAllByRole('term').map((t) => t.textContent)
    expect(termos.slice(0, 3)).toEqual(['Faturamento', 'Atendimentos', 'Ticket médio'])
    expect(within(aba).getByText('R$ 53,33')).toBeInTheDocument()

    // Com um dia só não há gráfico (os cartões já dizem tudo).
    expect(within(aba).queryByRole('img', { name: 'Faturamento por dia' })).not.toBeInTheDocument()

    // Tempos: "tempo típico" (mediana) grande e a média em texto menor.
    const permanencia = within(aba).getByText('Tempo no lava-jato').closest('div')!
    expect(permanencia).toHaveTextContent('1 h 05 min')
    expect(permanencia).toHaveTextContent('tempo típico')
    expect(permanencia).toHaveTextContent('média: 5 h 40 min')
    expect(within(aba).getByText(/não é distorcido por casos extremos/)).toBeInTheDocument()

    // Tabelas.
    const formas = within(aba).getByRole('table', { name: 'Atendimentos e faturamento por forma de pagamento' })
    const linhaCredito = within(formas).getByRole('row', { name: /Crédito/ })
    expect(linhaCredito).toHaveTextContent('R$ 50,00')
    expect(within(formas).getAllByRole('row')).toHaveLength(5) // cabeçalho + 4 formas
    const operadores = within(aba).getByRole('table', { name: 'Lavagens que cada pessoa iniciou e concluiu' })
    expect(within(operadores).getByRole('row', { name: /Davi/ })).toHaveTextContent('32')
  })

  it('troca de período pelos atalhos e mostra o gráfico com o resumo e a tabela dos dias', async () => {
    const { fetchFalso } = servidorFalso({ usuario: admin, relatorio: comMovimento })
    const usuario = userEvent.setup()
    const aba = await abrirFinancas()
    await within(aba).findByText('R$ 160,00')

    await usuario.click(within(aba).getByRole('radio', { name: 'Últimos 7 dias' }))

    await waitFor(() => expect(within(aba).getByRole('status')).toHaveTextContent('04/03/2027 a 10/03/2027'))
    const grafico = within(aba).getByRole('img', { name: 'Faturamento por dia' })
    expect(grafico).toHaveAccessibleDescription('Melhor dia: 09/03, com R$ 80,00. 5 dias sem atendimento.')
    const dias = within(aba).getByRole('table', { name: 'Faturamento e atendimentos de cada dia' })
    expect(within(dias).getAllByRole('row')).toHaveLength(8) // cabeçalho + 7 dias, inclusive os vazios
    expect(within(dias).getByRole('row', { name: /09\/03\/2027/ })).toHaveTextContent('R$ 80,00')

    await usuario.click(within(aba).getByRole('radio', { name: 'Últimos 30 dias' }))
    await waitFor(() => expect(within(aba).getByRole('status')).toHaveTextContent('09/02/2027 a 10/03/2027'))

    expect(periodosPedidos(fetchFalso)).toEqual([
      '2027-03-10..2027-03-10',
      '2027-03-04..2027-03-10',
      '2027-02-09..2027-03-10',
    ])
  })

  it('personalizado: valida as datas antes de pedir e pede o período escolhido', async () => {
    const { fetchFalso } = servidorFalso({ usuario: admin, relatorio: comMovimento })
    const usuario = userEvent.setup()
    const aba = await abrirFinancas()
    await within(aba).findByText('R$ 160,00')

    await usuario.click(within(aba).getByRole('radio', { name: 'Personalizado' }))
    const de = within(aba).getByLabelText('De')
    const ate = within(aba).getByLabelText('Até')
    expect(de).toHaveValue('2027-03-04')
    await waitFor(() => expect(periodosPedidos(fetchFalso)).toContain('2027-03-04..2027-03-10'))

    // Fim antes do início: erro no campo e nenhum pedido novo.
    await usuario.clear(ate)
    await usuario.type(ate, '2027-03-01')
    expect(await within(aba).findByText('A data final precisa ser igual ou depois da inicial.')).toBeInTheDocument()
    expect(ate).toHaveAttribute('aria-invalid', 'true')

    // Mais de 31 dias.
    await usuario.clear(de)
    await usuario.type(de, '2027-01-01')
    await usuario.clear(ate)
    await usuario.type(ate, '2027-03-10')
    expect(await within(aba).findByText('Escolha um período de até 31 dias.')).toBeInTheDocument()

    await usuario.clear(de)
    await usuario.type(de, '2027-03-01')
    await waitFor(() => expect(within(aba).getByRole('status')).toHaveTextContent('01/03/2027 a 10/03/2027'))
    expect(periodosPedidos(fetchFalso).every((p) => !p.startsWith('2027-01-01'))).toBe(true)
  })

  it('período sem atendimentos mostra o estado vazio', async () => {
    servidorFalso({ usuario: admin })
    const aba = await abrirFinancas()

    expect(await within(aba).findByText('Nenhum atendimento neste período')).toBeInTheDocument()
    expect(within(aba).queryByText('Faturamento')).not.toBeInTheDocument()
  })

  it('mostra o carregando e, com erro, "Tentar de novo" busca outra vez', async () => {
    let falhar = true
    let soltar: () => void = () => {}
    const espera = new Promise<void>((resolver) => (soltar = resolver))
    servidorFalso({
      usuario: admin,
      relatorio: (periodo) => {
        if (falhar) return respostaJson(500, { erro: { codigo: 'erro_interno', mensagem: 'Erro interno' } })
        return comMovimento(periodo)
      },
    })
    const fetchOriginal = globalThis.fetch
    vi.stubGlobal(
      'fetch',
      vi.fn(async (entrada: RequestInfo | URL, init?: RequestInit) => {
        if (String(entrada).includes('/relatorios')) await espera
        return fetchOriginal(entrada, init)
      }),
    )
    const aba = await abrirFinancas()

    expect(await within(aba).findByText('Carregando o relatório…')).toBeInTheDocument()
    soltar()
    expect(await within(aba).findByText(/Não deu para carregar o relatório/)).toBeInTheDocument()

    falhar = false
    await userEvent.setup().click(within(aba).getByRole('button', { name: 'Tentar de novo' }))
    expect(await within(aba).findByText('R$ 160,00')).toBeInTheDocument()
  })

  it('valores em R$ com o formato brasileiro, inclusive milhares', async () => {
    servidorFalso({
      usuario: admin,
      relatorio: (periodo) =>
        relatorioFalso(periodo, {
          totais: { faturamento_centavos: 1234567, atendimentos: 250, ticket_medio_centavos: 4938 },
        }),
    })
    const aba = await abrirFinancas()

    expect(await within(aba).findByText('R$ 12.345,67')).toBeInTheDocument()
    expect(within(aba).getByText('R$ 49,38')).toBeInTheDocument()
    expect(within(aba).getAllByText('—').length).toBeGreaterThanOrEqual(3) // tempos sem dado
  })
})

describe('/admin: Configurações > Prioridade da fila', () => {
  async function abrir() {
    renderizarEm('/admin')
    return screen.findByRole('form', { name: 'Prioridade da fila' })
  }

  it('mostra o N salvo e o exemplo, que acompanha o que é digitado', async () => {
    servidorFalso({ usuario: admin })
    const cartao = await abrir()
    const campo = within(cartao).getByLabelText('A cada N clientes novos, 1 cliente antigo')

    expect(campo).toHaveValue('2')
    expect(campo).toHaveAttribute('inputmode', 'numeric')
    expect(cartao).toHaveTextContent('Com N = 2, a fila chama novo, novo, antigo, novo…')

    await userEvent.setup().type(campo, '{backspace}3')
    expect(cartao).toHaveTextContent('Com N = 3, a fila chama novo, novo, novo, antigo, novo…')
  })

  it.each([
    ['0', 'Informe um número de 1 a 10'],
    ['11', 'Informe um número de 1 a 10'],
    ['', 'Informe um número de 1 a 10'],
  ])('recusa "%s" sem enviar', async (valor, mensagem) => {
    const { enviados } = servidorFalso({ usuario: admin })
    const usuario = userEvent.setup()
    const cartao = await abrir()
    const campo = within(cartao).getByLabelText('A cada N clientes novos, 1 cliente antigo')

    await usuario.clear(campo)
    if (valor) await usuario.type(campo, valor)
    await usuario.click(within(cartao).getByRole('button', { name: 'Salvar prioridade' }))

    expect(await within(cartao).findByText(mensagem)).toBeInTheDocument()
    expect(campo).toHaveAttribute('aria-invalid', 'true')
    expect(campo).toHaveFocus()
    expect(enviados('PATCH', '/configuracoes')).toEqual([])
  })

  it('salva um N válido, só com a chave dele, e avisa', async () => {
    const { enviados, estado } = servidorFalso({ usuario: admin })
    const usuario = userEvent.setup()
    const cartao = await abrir()
    const campo = within(cartao).getByLabelText('A cada N clientes novos, 1 cliente antigo')

    await usuario.clear(campo)
    await usuario.type(campo, '4')
    expect(cartao).toHaveTextContent('Há alterações na prioridade da fila ainda não salvas.')
    await usuario.click(within(cartao).getByRole('button', { name: 'Salvar prioridade' }))

    expect(await screen.findByText('Prioridade da fila salva')).toBeInTheDocument()
    expect(enviados('PATCH', '/configuracoes')).toEqual([{ prioridade_n: 4 }])
    expect(estado.config.prioridade_n).toBe(4)
    expect(cartao).not.toHaveTextContent('ainda não salvas')
  })

  it('erro da API no salvar aparece perto do botão', async () => {
    const { estado } = servidorFalso({ usuario: admin })
    estado.antes = (metodo, caminho) => {
      if (metodo === 'PATCH' && caminho === '/configuracoes') throw new TypeError('rede caiu')
    }
    const usuario = userEvent.setup()
    const cartao = await abrir()
    const campo = within(cartao).getByLabelText('A cada N clientes novos, 1 cliente antigo')

    await usuario.clear(campo)
    await usuario.type(campo, '5')
    await usuario.click(within(cartao).getByRole('button', { name: 'Salvar prioridade' }))

    expect(await within(cartao).findByRole('alert')).toHaveTextContent('Não deu para salvar')
  })
})
