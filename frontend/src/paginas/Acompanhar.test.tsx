import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import type { Acompanhamento } from '@/lib/acompanhamento'
import { instalarFonteFalsa, ultimaFonte } from '@/test/fonteFalsa'
import { renderizarEm, respostaJson, simularApi } from '@/test/renderizar'

const TOKEN = 'tokenDeTeste_1234567890'
const URL = `/acompanhar/${TOKEN}`

function pedido(extra: Partial<Acompanhamento> = {}): Acompanhamento {
  return {
    primeiro_nome: 'Ana',
    veiculo: 'Onix (ABC1D23)',
    tipo_lavagem: 'Lavagem simples',
    status: 'aguardando',
    posicao: 2,
    previsao_ativa: true,
    previsto: '2027-03-10T13:00:00+00:00', // 10:00 em Recife
    minutos_restantes: 60,
    atrasado: false,
    chegada_em: '2027-03-10T12:00:00+00:00', // 09:00 em Recife
    iniciado_em: null,
    concluido_em: null,
    ...extra,
  }
}

function comPedido(dados: Acompanhamento | (() => Response)) {
  return simularApi({
    [`GET /acompanhar/${TOKEN}`]: () => (typeof dados === 'function' ? dados() : respostaJson(200, dados)),
  })
}

const EXPIRADO = {
  erro: { codigo: 'nao_encontrado', mensagem: 'Este link de acompanhamento não existe ou já expirou' },
}

describe('/acompanhar/:token', () => {
  it('mostra carregando e depois o pedido com a posição e a previsão', async () => {
    comPedido(pedido())
    renderizarEm(URL)

    expect(screen.getByText('Carregando o seu pedido…')).toBeInTheDocument()
    expect(await screen.findByRole('heading', { level: 1, name: 'Olá, Ana!' })).toBeInTheDocument()
    expect(screen.getByText('Onix (ABC1D23)')).toBeInTheDocument()
    expect(screen.getByText('Lavagem simples')).toBeInTheDocument()
    const situacao = screen.getByRole('region', { name: 'Situação agora' })
    expect(within(situacao).getByText('2º na fila')).toBeInTheDocument()
    expect(situacao).toHaveTextContent('Pronto por volta de 10:00')
  })

  it('linha do tempo marca as etapas feitas e a atual sem depender da cor', async () => {
    comPedido(pedido({ status: 'em_lavagem', posicao: null, iniciado_em: '2027-03-10T12:10:00+00:00' }))
    renderizarEm(URL)

    const etapas = await screen.findByRole('list', { name: 'Etapas do seu pedido' })
    const itens = within(etapas).getAllByRole('listitem')
    // O número da etapa é decorativo (aria-hidden); o nome e "(feito)/(agora)" dizem o estado.
    expect(itens.map((i) => i.textContent)).toEqual([
      'Chegou (feito)às 09:00',
      'Na fila (feito)',
      '3Lavando (agora)às 09:10',
      '4Pronto',
      '5Entregue',
    ])
    expect(itens[2]).toHaveAttribute('aria-current', 'step')
    expect(itens[3]).toHaveTextContent('Pronto')
    expect(itens[3]).not.toHaveAttribute('aria-current')
    expect(screen.getByText('Seu carro está sendo lavado')).toBeInTheDocument()
  })

  it('pronto e entregue: destaque de sucesso e todas as etapas feitas na entrega', async () => {
    comPedido(pedido({ status: 'entregue', posicao: null, previsto: null, concluido_em: '2027-03-10T12:40:00+00:00' }))
    renderizarEm(URL)

    expect(await screen.findByText('Carro entregue')).toBeInTheDocument()
    const itens = within(screen.getByRole('list', { name: 'Etapas do seu pedido' })).getAllByRole('listitem')
    for (const item of itens) expect(item).toHaveTextContent('(feito)')
    expect(screen.queryByText(/Pronto por volta/)).not.toBeInTheDocument()
  })

  it('link expirado ou inválido: mensagem amigável e caminho para a página inicial', async () => {
    comPedido(() => respostaJson(404, EXPIRADO))
    renderizarEm(URL)

    expect(await screen.findByRole('heading', { name: 'Este link expirou ou não existe' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ir para a página inicial' })).toHaveAttribute('href', '/')
    expect(screen.queryByRole('link', { name: 'Criar conta' })).not.toBeInTheDocument()
  })

  it('limite de tentativas (429) não fica tentando de novo', async () => {
    const fetch = comPedido(() =>
      respostaJson(429, { erro: { codigo: 'muitas_tentativas', mensagem: 'Muitas tentativas' } }),
    )
    renderizarEm(URL)

    expect(await screen.findByRole('heading', { name: 'Muitas tentativas' })).toBeInTheDocument()
    expect(fetch.mock.calls.filter(([url]) => String(url).includes('/acompanhar/'))).toHaveLength(1)
  })

  it('rodapé convida para criar conta', async () => {
    comPedido(pedido())
    renderizarEm(URL)

    const convite = await screen.findByRole('complementary', {
      name: 'Gostou? Crie sua conta e agende a próxima lavagem',
    })
    expect(within(convite).getByRole('link', { name: 'Criar conta' })).toHaveAttribute('href', '/login?aba=criar')
  })

  it('tempo real: abre o SSE do token, atualiza sozinho e mostra a reconexão', async () => {
    instalarFonteFalsa()
    comPedido(pedido())
    renderizarEm(URL)
    await screen.findByText('2º na fila')

    const fonte = ultimaFonte()
    expect(fonte.url).toBe(`/api/v1/acompanhar/${TOKEN}/eventos`)
    fonte.emitir('acompanhamento', pedido({ posicao: 1 }))
    expect(await screen.findByText('Você é o próximo')).toBeInTheDocument()
    expect(screen.getByText('Ao vivo')).toBeInTheDocument()

    fonte.falhar()
    expect(await screen.findByText('Reconectando…')).toBeInTheDocument()

    fonte.emitir('acompanhamento', pedido({ status: 'concluido', posicao: null, previsto: null }))
    expect(await screen.findByText('Pronto para retirada')).toBeInTheDocument()
    await waitFor(() => expect(screen.getByText('Ao vivo')).toBeInTheDocument())
  })

  it('não abre o tempo real para um link inválido', async () => {
    instalarFonteFalsa()
    comPedido(() => respostaJson(404, EXPIRADO))
    renderizarEm(URL)

    await screen.findByRole('heading', { name: 'Este link expirou ou não existe' })
    expect(() => ultimaFonte()).toThrow()
  })

  it('funciona no celular sem login (o menu mostra só Entrar)', async () => {
    comPedido(pedido())
    renderizarEm(URL)
    await screen.findByRole('heading', { name: 'Olá, Ana!' })

    await userEvent.tab()
    expect(screen.queryByText('Sair')).not.toBeInTheDocument()
  })
})
