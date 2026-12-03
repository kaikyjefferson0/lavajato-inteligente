/**
 * Aba Ao vivo do /admin: indicadores do dia, vagas, fila, prontos e agenda, atualizados pelo SSE.
 * Relógio fixo: quarta, 10/03/2027, 09:00 em Recife (12:00 UTC).
 */
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Atendimento } from '@/lib/agenda'
import { instalarFonteFalsa, ultimaFonte } from '@/test/fonteFalsa'
import { renderizarEm, respostaJson, usuarioFalso } from '@/test/renderizar'
import { atendimentoFalso, fixarRelogio, HOJE, relatorioFalso, servidorFalso } from '@/test/servidorFalso'

beforeEach(() => fixarRelogio())
afterEach(() => vi.useRealTimers())

const admin = usuarioFalso('admin', { id: 7, nome: 'Dona' })

function cena(): Atendimento[] {
  return [
    atendimentoFalso({
      id: 1,
      nome_cliente: 'Bia Souza',
      placa: 'BIA1A11',
      status: 'aguardando',
      data_agendada: HOJE,
      chegada_em: '2027-03-10T11:30:00+00:00',
      cliente_novo: true,
    }),
    atendimentoFalso({
      id: 2,
      nome_cliente: 'Caio Lima',
      placa: 'CAI2B22',
      status: 'em_lavagem',
      data_agendada: HOJE,
      chegada_em: '2027-03-10T11:20:00+00:00',
      iniciado_em: '2027-03-10T11:48:00+00:00',
      cliente_novo: false,
    }),
    atendimentoFalso({
      id: 3,
      nome_cliente: 'Duda Reis',
      placa: 'DUD3C33',
      status: 'concluido',
      data_agendada: HOJE,
      chegada_em: '2027-03-10T11:00:00+00:00',
      iniciado_em: '2027-03-10T11:05:00+00:00',
      concluido_em: '2027-03-10T11:40:00+00:00',
      preco_centavos: 5000,
      cliente_novo: false,
    }),
    atendimentoFalso({ id: 4, nome_cliente: 'Eva Melo', data_agendada: HOJE, horario_agendado: '14:00' }),
    atendimentoFalso({ id: 5, nome_cliente: 'Fábio', data_agendada: HOJE, status: 'nao_compareceu' }),
  ]
}

function comEntregas() {
  return relatorioFalso(
    { de: HOJE, ate: HOJE },
    {
      totais: { faturamento_centavos: 8000, atendimentos: 2, ticket_medio_centavos: 4000 },
      tempos_min: {
        espera: { media: 14, mediana: 12 },
        lavagem: { media: 30, mediana: 30 },
        permanencia: { media: 60, mediana: 55 },
      },
    },
  )
}

function indicador(regiao: HTMLElement, rotulo: string): string {
  const termo = within(regiao).getByText(rotulo, { selector: 'dt' })
  return termo.parentElement?.textContent ?? ''
}

function pedidos(fetchFalso: ReturnType<typeof servidorFalso>['fetchFalso'], caminho: string): number {
  return fetchFalso.mock.calls.filter(([e]) => new URL(String(e), 'http://teste').pathname === `/api/v1${caminho}`).length
}

describe('/admin: Ao vivo', () => {
  it('abre direto pela URL e mostra os números do dia, as vagas, a fila, os prontos e a agenda', async () => {
    servidorFalso({ usuario: admin, atendimentos: cena(), relatorio: comEntregas })
    renderizarEm('/admin?aba=ao-vivo')

    expect(await screen.findByRole('tab', { name: 'Ao vivo' })).toHaveAttribute('aria-selected', 'true')
    const aba = await screen.findByRole('region', { name: 'Ao vivo' })
    await within(aba).findByText('R$ 80,00')

    expect(indicador(aba, 'Na fila')).toContain('1')
    expect(indicador(aba, 'Na fila')).toContain('Próximo: Bia Souza')
    expect(indicador(aba, 'Lavando')).toContain('1 de 2')
    expect(indicador(aba, 'Lavando')).toContain('1 vaga livre')
    expect(indicador(aba, 'Prontos')).toContain('1')
    expect(indicador(aba, 'Para chegar')).toContain('Próximo às 14:00')
    expect(indicador(aba, 'Entregues hoje')).toContain('Espera típica: 12 min')

    const vagas = within(aba).getByRole('region', { name: /Vagas/ })
    expect(within(vagas).getByText('Caio Lima')).toBeInTheDocument()
    expect(within(vagas).getByText('Lavando há 12 min')).toBeInTheDocument()
    expect(within(vagas).getByText('Vaga livre')).toBeInTheDocument()

    const fila = within(aba).getByRole('region', { name: /Fila agora/ })
    expect(within(fila).getByLabelText('1º da fila')).toBeInTheDocument()
    expect(within(fila).getByText(/Prioridade: primeira visita|Ordem de chegada/)).toBeInTheDocument()
    expect(within(fila).getByText('Novo')).toBeInTheDocument()

    const prontos = within(aba).getByRole('region', { name: /Prontos para retirada/ })
    expect(within(prontos).getByText('Duda Reis')).toBeInTheDocument()
    expect(within(prontos).getByText('R$ 50,00')).toBeInTheDocument()

    const agenda = within(aba).getByRole('region', { name: /Ainda vão chegar hoje/ })
    expect(within(agenda).getByText('Eva Melo')).toBeInTheDocument()
    expect(within(agenda).getByText('1 cliente não compareceu hoje.')).toBeInTheDocument()

    // Só leitura: nenhuma ação de operação nesta aba.
    expect(within(aba).queryByRole('button', { name: /Iniciar|Concluir|Entregar/ })).not.toBeInTheDocument()
  })

  it('trocar de aba muda a URL; Configurações é o padrão e não aparece na URL', async () => {
    servidorFalso({ usuario: admin })
    const { router } = renderizarEm('/admin')
    const usuario = userEvent.setup()

    expect(await screen.findByRole('tab', { name: 'Configurações' })).toHaveAttribute('aria-selected', 'true')
    await usuario.click(screen.getByRole('tab', { name: 'Ao vivo' }))
    expect(router.state.location.search).toBe('?aba=ao-vivo')
    await usuario.click(screen.getByRole('tab', { name: 'Configurações' }))
    expect(router.state.location.search).toBe('')
  })

  it('aba desconhecida na URL abre Configurações', async () => {
    servidorFalso({ usuario: admin })
    renderizarEm('/admin?aba=nao-existe')
    expect(await screen.findByRole('tab', { name: 'Configurações' })).toHaveAttribute('aria-selected', 'true')
  })

  it('sem movimento: cada bloco diz que está vazio, e as vagas aparecem livres', async () => {
    servidorFalso({ usuario: admin })
    renderizarEm('/admin?aba=ao-vivo')
    const aba = await screen.findByRole('region', { name: 'Ao vivo' })

    expect(await within(aba).findByText('Ninguém esperando na fila.')).toBeInTheDocument()
    expect(within(aba).getByText('Nenhum carro esperando retirada.')).toBeInTheDocument()
    expect(within(aba).getAllByText('Vaga livre')).toHaveLength(2)
    expect(await within(aba).findByText('Nenhum agendamento pendente para hoje.')).toBeInTheDocument()
    expect(indicador(aba, 'Na fila')).toContain('Ninguém esperando')
  })

  it('evento da fila no SSE atualiza a tela e pede de novo a agenda e os números de hoje', async () => {
    instalarFonteFalsa()
    const servidor = servidorFalso({ usuario: admin, atendimentos: cena(), relatorio: comEntregas })
    renderizarEm('/admin?aba=ao-vivo')
    const aba = await screen.findByRole('region', { name: 'Ao vivo' })
    ultimaFonte().emitir('estado', { fila: await servidor.consultar('/fila') })
    await within(aba).findByText('R$ 80,00')
    expect(await within(aba).findByText('Ao vivo', { selector: 'span' })).toBeInTheDocument()
    const relatoriosAntes = pedidos(servidor.fetchFalso, '/relatorios')
    const agendaAntes = pedidos(servidor.fetchFalso, '/atendimentos')

    // O operador entrega o carro da Duda e inicia o da Bia.
    const [bia, , duda] = servidor.estado.atendimentos
    Object.assign(duda!, { status: 'entregue', entregue_em: '2027-03-10T11:59:00+00:00', forma_pagamento: 'pix' })
    Object.assign(bia!, { status: 'em_lavagem', iniciado_em: '2027-03-10T11:59:00+00:00' })
    ultimaFonte().emitir('fila', await servidor.consultar('/fila'))

    expect(await within(aba).findByText('Ninguém esperando na fila.')).toBeInTheDocument()
    expect(within(aba).getByText('Nenhum carro esperando retirada.')).toBeInTheDocument()
    expect(indicador(aba, 'Lavando')).toContain('2 de 2')
    expect(indicador(aba, 'Lavando')).toContain('Todas as vagas ocupadas')
    await waitFor(() => expect(pedidos(servidor.fetchFalso, '/relatorios')).toBeGreaterThan(relatoriosAntes))
    await waitFor(() => expect(pedidos(servidor.fetchFalso, '/atendimentos')).toBeGreaterThan(agendaAntes))
  })

  it('a fila não carrega: erro com "Tentar de novo", que busca de novo', async () => {
    const servidor = servidorFalso({ usuario: admin, atendimentos: cena() })
    const original = servidor.fetchFalso.getMockImplementation()!
    let falhar = true
    servidor.fetchFalso.mockImplementation(async (entrada, init) => {
      const caminho = new URL(String(entrada), 'http://teste').pathname
      if (falhar && caminho === '/api/v1/fila') {
        return respostaJson(500, { erro: { codigo: 'erro_interno', mensagem: 'Erro interno' } })
      }
      return original(entrada, init)
    })
    renderizarEm('/admin?aba=ao-vivo')

    const alerta = await screen.findByRole('alert', {}, { timeout: 5000 })
    expect(alerta).toHaveTextContent('Não deu para carregar a fila.')
    falhar = false
    await userEvent.setup().click(within(alerta).getByRole('button', { name: 'Tentar de novo' }))
    expect(await screen.findByText('Bia Souza')).toBeInTheDocument()
  })
})
