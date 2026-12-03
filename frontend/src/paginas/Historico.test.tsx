/**
 * Aba Histórico do /admin: atendimentos passados com filtros, paginação e a linha do tempo.
 * Relógio fixo: quarta, 10/03/2027, 09:00 em Recife (12:00 UTC).
 */
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Atendimento } from '@/lib/agenda'
import { renderizarEm, respostaJson, usuarioFalso } from '@/test/renderizar'
import { atendimentoFalso, fixarRelogio, HOJE, servidorFalso } from '@/test/servidorFalso'

beforeEach(() => fixarRelogio())
afterEach(() => vi.useRealTimers())

const admin = usuarioFalso('admin', { id: 7, nome: 'Dona' })
const bia = usuarioFalso('operador', { id: 9, nome: 'Bia Operadora' })

function entregue(extra: Partial<Atendimento>): Atendimento {
  return atendimentoFalso({
    status: 'entregue',
    data_agendada: HOJE,
    origem: 'balcao',
    horario_agendado: null,
    chegada_em: '2027-03-10T11:00:00+00:00',
    entregue_em: '2027-03-10T11:50:00+00:00',
    forma_pagamento: 'pix',
    preco_centavos: 3000,
    ...extra,
  })
}

async function abrirHistorico() {
  renderizarEm('/admin?aba=historico')
  return screen.findByRole('region', { name: 'Histórico' })
}

function pedidos(fetchFalso: ReturnType<typeof servidorFalso>['fetchFalso']): URLSearchParams[] {
  return fetchFalso.mock.calls
    .map(([e]) => new URL(String(e), 'http://teste'))
    .filter((u) => u.pathname === '/api/v1/historico/atendimentos')
    .map((u) => u.searchParams)
}

describe('/admin: Histórico de atendimentos', () => {
  it('abre nos últimos 7 dias, com a tabela, o status e o valor pago', async () => {
    const { fetchFalso } = servidorFalso({
      usuario: admin,
      atendimentos: [
        entregue({ id: 1, nome_cliente: 'Ana Lima', placa: 'ABC1D23' }),
        atendimentoFalso({ id: 2, nome_cliente: 'Caio', data_agendada: '2027-03-08', status: 'cancelado' }),
      ],
    })
    const aba = await abrirHistorico()

    expect(await within(aba).findByText('2 atendimentos')).toBeInTheDocument()
    const ultimo = pedidos(fetchFalso).at(-1)!
    expect(ultimo.get('de')).toBe('2027-03-04')
    expect(ultimo.get('ate')).toBe(HOJE)
    expect(ultimo.get('pagina')).toBe('1')

    const tabela = within(aba).getByRole('table')
    const linhas = within(tabela).getAllByRole('row')
    expect(within(linhas[1]!).getByText('Ana Lima')).toBeInTheDocument()
    expect(within(linhas[1]!).getByText('Entregue')).toBeInTheDocument()
    expect(within(linhas[1]!).getByText('R$ 30,00')).toBeInTheDocument()
    expect(within(linhas[1]!).getByText('PIX')).toBeInTheDocument()
    expect(within(linhas[2]!).getByText('Cancelado')).toBeInTheDocument()
  })

  it('a busca espera parar de digitar e volta para a primeira página', async () => {
    const atendimentos = Array.from({ length: 25 }, (_, i) =>
      entregue({ id: 100 + i, nome_cliente: i === 0 ? 'José Álvaro' : `Cliente ${i}` }),
    )
    const { fetchFalso } = servidorFalso({ usuario: admin, atendimentos })
    const aba = await abrirHistorico()
    const usuario = userEvent.setup()

    await within(aba).findByText('25 atendimentos')
    const paginas = within(aba).getByRole('navigation', { name: 'Páginas do histórico' })
    expect(within(paginas).getByText('Página 1 de 2')).toBeInTheDocument()
    await usuario.click(within(paginas).getByRole('button', { name: /Próxima/ }))
    expect(await within(aba).findByText('Página 2 de 2')).toBeInTheDocument()
    expect(pedidos(fetchFalso).at(-1)!.get('pagina')).toBe('2')

    await usuario.type(within(aba).getByLabelText('Buscar placa ou nome'), 'jose')
    expect(await within(aba).findByText('1 atendimento')).toBeInTheDocument()
    const comBusca = pedidos(fetchFalso).filter((p) => p.get('busca'))
    // Um pedido só, com a palavra inteira, já na primeira página.
    expect(comBusca.map((p) => p.get('busca'))).toEqual(['jose'])
    expect(comBusca[0]!.get('pagina')).toBe('1')
    expect(within(aba).getAllByText('José Álvaro').length).toBeGreaterThan(0)
  })

  it('sem resultado com filtro: diz isso e oferece limpar os filtros', async () => {
    servidorFalso({ usuario: admin, atendimentos: [entregue({ id: 1 })] })
    const aba = await abrirHistorico()
    const usuario = userEvent.setup()
    await within(aba).findByText('1 atendimento')

    await usuario.type(within(aba).getByLabelText('Buscar placa ou nome'), 'zzz')
    expect(await within(aba).findByText('Nenhum atendimento encontrado')).toBeInTheDocument()
    expect(within(aba).getByText('Nenhum atendimento passa nesses filtros no período.')).toBeInTheDocument()
    const limpar = within(aba).getAllByRole('button', { name: 'Limpar filtros' })
    await usuario.click(limpar.at(-1)!)
    expect(await within(aba).findByText('1 atendimento')).toBeInTheDocument()
    expect(within(aba).getByLabelText('Buscar placa ou nome')).toHaveValue('')
  })

  it('a linha do tempo mostra quem fez cada etapa, o desfazer e o aviso do WhatsApp', async () => {
    servidorFalso({
      usuario: admin,
      equipe: [bia],
      atendimentos: [entregue({ id: 1, nome_cliente: 'Ana Lima', placa: 'ABC1D23' })],
      linhaDoTempo: {
        1: {
          eventos: [
            { id: 1, em: '2027-03-10T11:00:00+00:00', tipo: 'criado', status_de: null, status_para: 'aguardando', usuario: { id: 9, nome: 'Bia Operadora' }, detalhe: null },
            { id: 2, em: '2027-03-10T11:05:00+00:00', tipo: 'status', status_de: 'aguardando', status_para: 'em_lavagem', usuario: { id: 9, nome: 'Bia Operadora' }, detalhe: { motivo: 'primeira_visita', posicao: 1 } },
            { id: 3, em: '2027-03-10T11:06:00+00:00', tipo: 'status', status_de: 'em_lavagem', status_para: 'aguardando', usuario: { id: 9, nome: 'Bia Operadora' }, detalhe: null },
          ],
          avisos: [
            { id: 8, atendimento_id: 1, nome_cliente: 'Ana Lima', placa: 'ABC1D23', tipo: 'iniciou', status: 'ignorada', erro_codigo: 'sem_consentimento', erro: 'O cliente não autorizou avisos pelo WhatsApp', tentativas: 0, criado_em: '2027-03-10T11:05:00+00:00', atualizado_em: '2027-03-10T11:05:00+00:00' },
          ],
        },
      },
    })
    const aba = await abrirHistorico()
    const usuario = userEvent.setup()
    // A tabela (tela larga) e os cartões (celular) estão os dois no DOM; o CSS mostra um só.
    const [botao] = await within(aba).findAllByRole('button', { name: 'Linha do tempo de Ana Lima, ABC1D23' })
    await usuario.click(botao!)

    const dialogo = await screen.findByRole('dialog', { name: 'Ana Lima · ABC1D23' })
    const linha = within(dialogo).getByRole('list')
    const itens = within(linha).getAllByRole('listitem')
    expect(itens.map((i) => i.textContent)).toEqual([
      expect.stringContaining('Cadastrou no balcão'),
      expect.stringContaining('Iniciou a lavagem'),
      expect.stringContaining('Aviso pelo WhatsApp: Lavagem iniciada'),
      expect.stringContaining('Desfez o início da lavagem'),
    ])
    expect(itens[1]).toHaveTextContent('Posição na fila: 1º · Prioridade: primeira visita')
    expect(itens[2]).toHaveTextContent('O cliente não autorizou avisos pelo WhatsApp')
    expect(within(itens[3]!).getByText('Desfeito')).toBeInTheDocument()
    expect(within(dialogo).getByText('R$ 30,00')).toBeInTheDocument()

    await usuario.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })

  it('erro ao carregar: mensagem e "Tentar de novo"', async () => {
    const servidor = servidorFalso({ usuario: admin, atendimentos: [entregue({ id: 1 })] })
    const original = servidor.fetchFalso.getMockImplementation()!
    let falhar = true
    servidor.fetchFalso.mockImplementation(async (entrada, init) => {
      const caminho = new URL(String(entrada), 'http://teste').pathname
      if (falhar && caminho === '/api/v1/historico/atendimentos') {
        return respostaJson(500, { erro: { codigo: 'erro_interno', mensagem: 'Erro interno' } })
      }
      return original(entrada, init)
    })
    const aba = await abrirHistorico()

    const alerta = await within(aba).findByRole('alert')
    expect(alerta).toHaveTextContent('Não deu para carregar o histórico.')
    falhar = false
    await userEvent.setup().click(within(alerta).getByRole('button', { name: 'Tentar de novo' }))
    expect(await within(aba).findByText('1 atendimento')).toBeInTheDocument()
  })
})

describe('/admin: Histórico de configurações e avisos', () => {
  async function abrirSecao(nome: string) {
    const aba = await abrirHistorico()
    await userEvent.setup().click(within(aba).getByRole('tab', { name: nome }))
    return aba
  }

  it('mudanças em linguagem simples: o que, antes e depois, quem e quando; o sistema com o motivo', async () => {
    servidorFalso({
      usuario: admin,
      mudancas: [
        { id: 'c3', origem: 'configuracao', chave: 'previsao_ativa', servico_id: null, servico_nome: null, valor_anterior: '1', valor_novo: '0', em: '2027-03-10T11:30:00+00:00', usuario: null, motivo: 'desligada automaticamente' },
        { id: 's1', origem: 'servico', chave: 'duracao_min', servico_id: 2, servico_nome: 'Lavagem completa', valor_anterior: '60', valor_novo: '70', em: '2027-03-09T12:00:00+00:00', usuario: { id: 7, nome: 'Dona' }, motivo: null },
        { id: 'c1', origem: 'configuracao', chave: 'whatsapp_avisos', servico_id: null, servico_nome: null, valor_anterior: 'iniciou,concluiu', valor_novo: 'iniciou,concluiu,entrega', em: '2027-03-08T12:00:00+00:00', usuario: { id: 7, nome: 'Dona' }, motivo: null },
      ],
    })
    const aba = await abrirSecao('Configurações')

    expect(await within(aba).findByText('3 mudanças')).toBeInTheDocument()
    const linhas = within(within(aba).getByRole('table')).getAllByRole('row').slice(1)
    expect(linhas[0]).toHaveTextContent('Tempo previsto')
    expect(linhas[0]).toHaveTextContent('Ligado')
    expect(linhas[0]).toHaveTextContent('Desligado')
    expect(linhas[0]).toHaveTextContent('Sistema')
    expect(linhas[0]).toHaveTextContent('desligada automaticamente')
    expect(linhas[1]).toHaveTextContent('Tempo da Lavagem completa')
    expect(linhas[1]).toHaveTextContent('60 min')
    expect(linhas[1]).toHaveTextContent('70 min')
    expect(linhas[1]).toHaveTextContent('Dona')
    expect(linhas[2]).toHaveTextContent('Lavagem iniciada, Carro pronto, Entrega')
  })

  it('avisos com status em texto e o motivo; o filtro de status vai para a API', async () => {
    const aviso = (id: number, status: 'falhou' | 'registrada', erro: string | null) => ({
      id, atendimento_id: id, nome_cliente: `Cliente ${id}`, placa: `ABC1D2${id}`, tipo: 'iniciou' as const,
      status, erro_codigo: null, erro, tentativas: status === 'falhou' ? 4 : 1,
      criado_em: `2027-03-10T1${id}:00:00+00:00`, atualizado_em: `2027-03-10T1${id}:00:00+00:00`,
    })
    const { fetchFalso } = servidorFalso({
      usuario: admin,
      avisos: [aviso(1, 'falhou', 'Conta do WhatsApp Business bloqueada'), aviso(2, 'registrada', null)],
    })
    const aba = await abrirSecao('Avisos do WhatsApp')
    const usuario = userEvent.setup()

    expect(await within(aba).findByText('2 avisos')).toBeInTheDocument()
    const linhas = within(within(aba).getByRole('table')).getAllByRole('row').slice(1)
    expect(linhas[0]).toHaveTextContent('Falhou')
    expect(linhas[0]).toHaveTextContent('Conta do WhatsApp Business bloqueada')
    expect(linhas[0]).toHaveTextContent('4 tentativas')
    expect(linhas[1]).toHaveTextContent('Modo teste (envio manual)')

    await usuario.click(within(aba).getByRole('combobox', { name: 'Status do aviso' }))
    await usuario.click(await screen.findByRole('option', { name: 'Falhou' }))
    expect(await within(aba).findByText('1 aviso')).toBeInTheDocument()
    const ultimo = fetchFalso.mock.calls
      .map(([e]) => new URL(String(e), 'http://teste'))
      .filter((u) => u.pathname === '/api/v1/historico/notificacoes')
      .at(-1)!
    expect(ultimo.searchParams.get('status')).toBe('falhou')
  })

  it('sem avisos no período: explica quando eles aparecem', async () => {
    servidorFalso({ usuario: admin })
    const aba = await abrirSecao('Avisos do WhatsApp')
    expect(await within(aba).findByText('Nenhum aviso encontrado')).toBeInTheDocument()
    expect(within(aba).getByText(/Os avisos aparecem quando uma lavagem começa/)).toBeInTheDocument()
  })
})
