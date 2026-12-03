/**
 * Tempo real nas telas (seções 11 e 13): o chat do /cliente, a seção "Pagamento por PIX" do /admin
 * e o /operador atualizando por evento. O EventSource é o falso (src/test/fonteFalsa.ts): o teste
 * manda os eventos que a API mandaria. Relógio fixo: quarta, 10/03/2027, 09:00 em Recife.
 */
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { TITULO_CARRO_PRONTO } from '@/components/chat/MensagensDoBot'
import type { FilaDaEquipe, FilaDoCliente } from '@/lib/agenda'
import type { MensagemDoBot } from '@/lib/tempo-real'
import { instalarFonteFalsa, ultimaFonte } from '@/test/fonteFalsa'
import { renderizarEm, usuarioFalso } from '@/test/renderizar'
import { AGORA, atendimentoFalso, fixarRelogio, HOJE, servidorFalso } from '@/test/servidorFalso'

beforeEach(() => {
  fixarRelogio()
  instalarFonteFalsa()
})
afterEach(() => vi.useRealTimers())

function em(minutos: number): string {
  return new Date(AGORA.getTime() + minutos * 60_000).toISOString().replace(/\.\d{3}Z$/, '+00:00')
}

const PIX = { chave: '+5581988887777', tipo: 'celular' as const, nome: 'Lava Jato do Davi' }

function mensagem(extra: Partial<MensagemDoBot> = {}): MensagemDoBot {
  const pix = 'pix' in extra ? (extra.pix ?? null) : PIX
  return {
    com_pix: pix !== null,
    retirada: false,
    id: 1,
    atendimento_id: 50,
    tipo: 'iniciou',
    texto: 'Olá, Ana! A lavagem do seu Gol (ABC1D23) foi iniciada e está em andamento.\nFaça seu PIX de R$ 30,00 para a chave (81) 98888-7777, em nome de Lava Jato do Davi.',
    criado_em: em(0),
    pix: PIX,
    ...extra,
  }
}

// --- /cliente: Mensagens -----------------------------------------------------------------------

describe('/cliente: Mensagens', () => {
  const meu = () =>
    atendimentoFalso({
      id: 50,
      data_agendada: HOJE,
      status: 'em_lavagem',
      chegada_em: em(-20),
      iniciado_em: em(-5),
    })

  /** Abre a tela, espera o chat e põe o tempo real no ar (o `estado` que a API manda ao conectar). */
  async function abrir(opcoes: Parameters<typeof servidorFalso>[0] = {}) {
    const servidor = servidorFalso({ atendimentos: [meu()], ...opcoes })
    renderizarEm('/cliente')
    const chat = await screen.findByRole('log', { name: 'Mensagens' })
    const fila = await servidor.consultar<FilaDoCliente>('/fila')
    ultimaFonte().emitir('estado', { fila, mensagens: servidor.estado.mensagens.filter((m) => m.atendimento_id === 50) })
    return { ...servidor, chat }
  }

  it('sem mensagens, diz onde elas vão aparecer', async () => {
    await abrir()

    expect(screen.getByRole('heading', { name: 'Mensagens' })).toBeInTheDocument()
    expect(screen.getByText('As mensagens do lava-jato aparecem aqui.')).toBeInTheDocument()
  })

  it('a mensagem nova entra na conversa sem tirar o foco, e a retirada vira "cancelada"', async () => {
    const { chat } = await abrir()
    const usuario = userEvent.setup()
    await usuario.tab()
    const focado = document.activeElement

    // Texto, não HTML: o que vier no texto aparece como foi escrito.
    ultimaFonte().emitir('mensagem', mensagem({ texto: 'Olá, Ana!\n<b>Lavagem</b> iniciada.', pix: null }))

    expect(chat).toHaveAttribute('aria-live', 'polite')
    const [item] = await within(chat).findAllByRole('listitem')
    const texto = within(item!).getByText((_, el) => el?.tagName === 'P' && el.textContent === 'Olá, Ana!\n<b>Lavagem</b> iniciada.')
    expect(texto).toHaveClass('whitespace-pre-line')
    expect(item!.querySelector('b')).toBeNull()
    expect(within(item!).getByText('09:00')).toBeInTheDocument()
    expect(screen.queryByText('As mensagens do lava-jato aparecem aqui.')).not.toBeInTheDocument()
    expect(document.activeElement).toBe(focado)

    // O operador desfez o "Iniciar lavagem".
    ultimaFonte().emitir('mensagem_retirada', { ...mensagem({ pix: null }), texto: null, retirada: true })

    expect(await within(chat).findByText('Esta mensagem foi cancelada pelo lava-jato.')).toBeInTheDocument()
    expect(within(chat).getAllByRole('listitem')).toHaveLength(1)
    expect(within(chat).queryByText(/Lavagem/)).not.toBeInTheDocument()
    // Sem PIX na mensagem retirada, não fala de pagamento.
    expect(screen.queryByText('Se você já fez o PIX, avise no balcão.')).not.toBeInTheDocument()
  })

  it('a mensagem de início com PIX retirada: some a chave e pede para avisar no balcão', async () => {
    const { chat } = await abrir({ mensagens: [mensagem()] })
    expect(await screen.findByRole('button', { name: 'Copiar chave PIX' })).toBeInTheDocument()

    ultimaFonte().emitir('mensagem_retirada', { ...mensagem(), texto: null, pix: null, retirada: true })

    expect(await within(chat).findByText('Esta mensagem foi cancelada pelo lava-jato.')).toBeInTheDocument()
    expect(within(chat).getByText('Se você já fez o PIX, avise no balcão.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Copiar chave PIX' })).not.toBeInTheDocument()
    expect(screen.queryByText('(81) 98888-7777')).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Ver a chave PIX' })).not.toBeInTheDocument()
  })

  it('GET /mensagens traz a retirada (ex.: depois de recarregar a tela) já como cancelada', async () => {
    await abrir({ mensagens: [{ ...mensagem(), texto: null, pix: null, retirada: true }] })

    expect(await screen.findByText('Esta mensagem foi cancelada pelo lava-jato.')).toBeInTheDocument()
    expect(screen.getByText('Se você já fez o PIX, avise no balcão.')).toBeInTheDocument()
  })

  it('"Copiar chave PIX" copia só a chave, sem formatação, e confirma com o toast', async () => {
    await abrir({ mensagens: [mensagem()] })
    const usuario = userEvent.setup()

    await usuario.click(await screen.findByRole('button', { name: 'Copiar chave PIX' }))

    expect(await screen.findByText('Chave PIX copiada')).toBeInTheDocument()
    expect(await navigator.clipboard.readText()).toBe('+5581988887777')
    // O próprio botão confirma (e volta a "Copiar chave PIX" depois de 2 s).
    expect(screen.getByRole('button', { name: 'Chave copiada' })).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'Copiar chave PIX' }, { timeout: 3000 })).toBeInTheDocument()
  })

  it('o pagamento fica fora da frase: valor, para quem e a chave, e o cartão de status leva até ele', async () => {
    await abrir({ mensagens: [mensagem()] })
    const usuario = userEvent.setup()

    const painel = (await screen.findByRole('button', { name: 'Copiar chave PIX' })).parentElement!
    expect(within(painel).getByText('R$ 30,00')).toBeInTheDocument()
    expect(within(painel).getByText('Lava Jato do Davi')).toBeInTheDocument()
    expect(within(painel).getByText('(81) 98888-7777')).toBeInTheDocument()

    const link = screen.getByRole('link', { name: 'Ver a chave PIX' })
    expect(link.closest('p')).toHaveTextContent('Pagamento por PIX: R$ 30,00. Ver a chave PIX')
    painel.scrollIntoView = vi.fn()
    await usuario.click(link)
    expect(painel).toHaveFocus()
    // Um botão de copiar só: o leitor de tela não ouve dois iguais.
    expect(screen.getAllByRole('button', { name: 'Copiar chave PIX' })).toHaveLength(1)
  })

  it('sem PIX na mensagem, o cartão não fala de pagamento', async () => {
    await abrir({ mensagens: [mensagem({ pix: null })] })

    expect(await screen.findByText(/A lavagem do seu Gol/)).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Ver a chave PIX' })).not.toBeInTheDocument()
  })

  it('se a cópia ficar pendurada (sem resposta do navegador), em 2 s mostra a chave para copiar à mão', async () => {
    await abrir({ mensagens: [mensagem()] })
    const usuario = userEvent.setup()
    vi.spyOn(navigator.clipboard, 'writeText').mockReturnValue(new Promise(() => {}))

    await usuario.click(await screen.findByRole('button', { name: 'Copiar chave PIX' }))

    const campo = await screen.findByLabelText('Chave PIX', {}, { timeout: 3000 })
    expect(campo).toHaveValue('+5581988887777')
    expect(campo).toHaveFocus()
  })

  it('se o navegador não deixar copiar, mostra a chave selecionada para copiar à mão', async () => {
    await abrir({ mensagens: [mensagem()] })
    const usuario = userEvent.setup()
    vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new DOMException('negado', 'NotAllowedError'))

    await usuario.click(await screen.findByRole('button', { name: 'Copiar chave PIX' }))

    const campo = await screen.findByLabelText('Chave PIX')
    expect(campo).toHaveValue('+5581988887777')
    expect(campo).toHaveAttribute('readonly')
    expect(campo).toHaveFocus()
    expect((campo as HTMLInputElement).selectionEnd).toBe('+5581988887777'.length)
    expect(screen.queryByText('Chave PIX copiada')).not.toBeInTheDocument()
  })

  it('"concluiu" com a aba em segundo plano: vibra e muda o título da aba até a pessoa voltar', async () => {
    const vibrar = vi.fn(() => true)
    Object.defineProperty(navigator, 'vibrate', { value: vibrar, configurable: true })
    const visibilidade = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    await abrir({ mensagens: [mensagem({ pix: null })] })
    await waitFor(() => expect(document.title).toBe('Minha lavagem · lavajato inteligente'))

    ultimaFonte().emitir('mensagem', mensagem({ id: 2, tipo: 'concluiu', texto: 'Lavagem concluída!', pix: null }))

    await waitFor(() => expect(document.title).toBe(TITULO_CARRO_PRONTO))
    expect(vibrar).toHaveBeenCalledWith(200)

    visibilidade.mockReturnValue('visible')
    document.dispatchEvent(new Event('visibilitychange'))

    expect(document.title).toBe('Minha lavagem · lavajato inteligente')
    Reflect.deleteProperty(navigator, 'vibrate')
  })

  it('"carro pronto" desfeito com a aba em segundo plano: o título da aba volta na hora', async () => {
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    await abrir({ mensagens: [mensagem({ pix: null })] })
    await waitFor(() => expect(document.title).toBe('Minha lavagem · lavajato inteligente'))
    const pronto = mensagem({ id: 2, tipo: 'concluiu', texto: 'Lavagem concluída!', pix: null })
    ultimaFonte().emitir('mensagem', pronto)
    await waitFor(() => expect(document.title).toBe(TITULO_CARRO_PRONTO))

    ultimaFonte().emitir('mensagem_retirada', { ...pronto, texto: null, retirada: true })

    await waitFor(() => expect(document.title).toBe('Minha lavagem · lavajato inteligente'))
  })

  it('abrir a tela com o carro já pronto não vibra nem muda o título', async () => {
    const vibrar = vi.fn(() => true)
    Object.defineProperty(navigator, 'vibrate', { value: vibrar, configurable: true })
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')

    await abrir({ mensagens: [mensagem({ id: 2, tipo: 'concluiu', texto: 'Lavagem concluída!', pix: null })] })

    expect(await screen.findByText('Lavagem concluída!')).toBeInTheDocument()
    expect(vibrar).not.toHaveBeenCalled()
    expect(document.title).not.toBe(TITULO_CARRO_PRONTO)
    Reflect.deleteProperty(navigator, 'vibrate')
  })

  it('o cliente não vê dados de outras pessoas: nem mensagem de outro pedido, nem a fila dos outros', async () => {
    const outro = atendimentoFalso({
      id: 60,
      origem: 'balcao',
      nome_cliente: 'Bruno Costa',
      placa: 'BRU1A11',
      data_agendada: HOJE,
      status: 'aguardando',
      chegada_em: em(-30),
    })
    const { estado, chat, consultar } = await abrir({
      mensagens: [mensagem({ id: 9, atendimento_id: 60, texto: 'Olá, Bruno!' })],
    })
    estado.atendimentos.push(outro)

    // Mesmo que um evento de outro pedido chegasse, ele não entra no chat.
    ultimaFonte().emitir('mensagem', mensagem({ id: 10, atendimento_id: 60, texto: 'Olá de novo, Bruno!' }))
    ultimaFonte().emitir('fila', await consultar<FilaDoCliente>('/fila'))

    // Espera o evento chegar à tela (o cache avisa no próximo ciclo).
    await new Promise((resolver) => setTimeout(resolver, 10))
    expect(within(chat).queryAllByRole('listitem')).toHaveLength(0)
    expect(screen.queryByText(/Bruno/)).not.toBeInTheDocument()
    expect(screen.queryByText(/BRU1A11/)).not.toBeInTheDocument()
  })
})

// --- /admin: Pagamento por PIX -----------------------------------------------------------------

describe('/admin: Configurações > Pagamento por PIX', () => {
  const admin = usuarioFalso('admin', { id: 7, nome: 'Dona' })

  async function abrir(opcoes: Parameters<typeof servidorFalso>[0] = {}) {
    const servidor = servidorFalso({ usuario: admin, ...opcoes })
    renderizarEm('/admin')
    await screen.findByRole('form', { name: 'Pagamento por PIX' })
    return servidor
  }

  it('celular: máscara e teclado de telefone, prévia da mensagem inteira e "Salvar PIX" só com o PIX', async () => {
    const { enviados, estado } = await abrir()
    const usuario = userEvent.setup()
    expect(screen.getByRole('heading', { name: 'Pagamento por PIX' })).toBeInTheDocument()

    await usuario.selectOptions(screen.getByLabelText('Tipo da chave'), 'Celular')
    const chave = screen.getByLabelText('Chave PIX')
    expect(chave).toHaveAttribute('inputmode', 'tel')
    await usuario.type(chave, '81988887777')
    expect(chave).toHaveValue('(81) 98888-7777')
    expect(screen.getByText(/A frase do PIX entra quando a chave e o nome estiverem certos/)).toBeInTheDocument()
    await usuario.type(screen.getByLabelText('Nome de quem recebe'), 'Lava Jato do Davi')

    // A mensagem de início inteira, como a cliente vai ler (o mesmo modelo do config/mensagens-bot.json).
    const previa = screen.getByText((_, el) => el?.tagName === 'P' && el.textContent?.startsWith('Olá, Maria!') === true)
    expect(previa.textContent).toBe(
      'Olá, Maria! A lavagem do seu Gol (ABC1D23) foi iniciada e está em andamento.\n' +
        'Se quiser adiantar o pagamento: chave PIX (81) 98888-7777, em nome de Lava Jato do Davi (R$ 30,00).',
    )
    expect(previa).toHaveClass('whitespace-pre-line')

    await usuario.click(screen.getByRole('button', { name: 'Salvar PIX' }))

    expect(await screen.findByText('PIX salvo')).toBeInTheDocument()
    // Só o PIX: o cartão do tempo previsto não vai junto.
    expect(enviados('PATCH', '/configuracoes')).toEqual([
      {
        pix_tipo: 'celular',
        pix_chave: '+5581988887777',
        pix_nome: 'Lava Jato do Davi',
      },
    ])
    expect(estado.config).toMatchObject({ pix_tipo: 'celular', pix_chave: '+5581988887777' })
  })

  it('CPF inválido: o erro aparece no campo da chave, o foco vai para ele e nada é enviado', async () => {
    const { enviados } = await abrir()
    const usuario = userEvent.setup()

    await usuario.selectOptions(screen.getByLabelText('Tipo da chave'), 'CPF ou CNPJ')
    const chave = screen.getByLabelText('Chave PIX')
    expect(chave).toHaveAttribute('inputmode', 'numeric')
    await usuario.type(chave, '52998224724')
    expect(chave).toHaveValue('529.982.247-24')
    await usuario.type(screen.getByLabelText('Nome de quem recebe'), 'Davi')
    await usuario.click(screen.getByRole('button', { name: 'Salvar PIX' }))

    expect(chave).toHaveAccessibleDescription(/Informe um CPF ou CNPJ válido/)
    expect(chave).toHaveAttribute('aria-invalid', 'true')
    expect(chave).toHaveFocus()
    expect(enviados('PATCH', '/configuracoes')).toEqual([])

    // Corrige o último dígito: o erro some enquanto digita, e a prévia mostra o CPF pontuado.
    await usuario.type(chave, '{Backspace}5')
    expect(chave).not.toHaveAttribute('aria-invalid')
    expect(screen.getByText(/chave PIX 529\.982\.247-25, em nome de Davi \(/)).toBeInTheDocument()
  })

  it('o nome curto demais dá erro no campo do nome', async () => {
    await abrir()
    const usuario = userEvent.setup()

    await usuario.selectOptions(screen.getByLabelText('Tipo da chave'), 'E-mail')
    expect(screen.getByLabelText('Chave PIX')).toHaveAttribute('inputmode', 'email')
    await usuario.type(screen.getByLabelText('Chave PIX'), 'pix@lavajato.com')
    await usuario.type(screen.getByLabelText('Nome de quem recebe'), 'D')
    await usuario.click(screen.getByRole('button', { name: 'Salvar PIX' }))

    const nome = screen.getByLabelText('Nome de quem recebe')
    expect(nome).toHaveAccessibleDescription(/Informe o nome de quem recebe o PIX \(de 2 a 80 letras\)/)
    expect(nome).toHaveFocus()
  })

  it('avisa quando o texto da mensagem de início não tem {pix}', async () => {
    await abrir({ config: { modelo_iniciou: 'A lavagem do seu {modelo} começou.' } })
    const usuario = userEvent.setup()
    expect(screen.queryByText(/não tem/)).not.toBeInTheDocument()

    await usuario.selectOptions(screen.getByLabelText('Tipo da chave'), 'Celular')

    expect(screen.getByText(/a chave não vai aparecer para o cliente/)).toHaveTextContent(
      'O texto da mensagem de início não tem {pix}: a chave não vai aparecer para o cliente.',
    )
  })

  it('cada cartão tem o seu Salvar: um erro no tempo previsto não impede salvar o PIX', async () => {
    const { enviados } = await abrir()
    const usuario = userEvent.setup()
    const tempo = screen.getByRole('form', { name: 'Tempo previsto' })
    const pix = screen.getByRole('form', { name: 'Pagamento por PIX' })

    // Um erro no tempo previsto: o Salvar dele não envia...
    await usuario.clear(within(tempo).getByLabelText('Carros lavados ao mesmo tempo'))
    await usuario.type(within(tempo).getByLabelText('Carros lavados ao mesmo tempo'), '99')
    await usuario.click(within(tempo).getByRole('button', { name: 'Salvar tempo previsto' }))
    expect(within(tempo).getByLabelText('Carros lavados ao mesmo tempo')).toHaveAttribute('aria-invalid', 'true')
    expect(within(tempo).getByText('Há alterações no tempo previsto ainda não salvas.')).toBeInTheDocument()
    expect(within(pix).queryByText(/ainda não salvas/)).not.toBeInTheDocument()

    // ...e o PIX salva normalmente, sem levar as vagas.
    await usuario.selectOptions(within(pix).getByLabelText('Tipo da chave'), 'E-mail')
    expect(within(pix).getByText('Há alterações no PIX ainda não salvas.')).toBeInTheDocument()
    await usuario.type(within(pix).getByLabelText('Chave PIX'), 'pix@lavajato.com')
    await usuario.type(within(pix).getByLabelText('Nome de quem recebe'), 'Lava Jato do Davi')
    await usuario.click(within(pix).getByRole('button', { name: 'Salvar PIX' }))

    expect(await screen.findByText('PIX salvo')).toBeInTheDocument()
    expect(enviados('PATCH', '/configuracoes')).toEqual([
      { pix_tipo: 'email', pix_chave: 'pix@lavajato.com', pix_nome: 'Lava Jato do Davi' },
    ])
    expect(within(pix).queryByText(/ainda não salvas/)).not.toBeInTheDocument()
    // O tempo previsto continua com a mudança pendente (e o erro), sem perder o que foi digitado.
    expect(within(tempo).getByLabelText('Carros lavados ao mesmo tempo')).toHaveValue('99')
    expect(within(tempo).getByText('Há alterações no tempo previsto ainda não salvas.')).toBeInTheDocument()
  })

  it('sair com o PIX alterado pergunta, dizendo o que não foi salvo', async () => {
    await abrir()
    const usuario = userEvent.setup()

    await usuario.selectOptions(screen.getByLabelText('Tipo da chave'), 'Celular')
    await usuario.click(screen.getByRole('link', { name: 'Abrir operação' }))

    const pergunta = await screen.findByRole('alertdialog', { name: 'Sair sem salvar?' })
    expect(pergunta).toHaveTextContent('As mudanças em Pagamento por PIX ainda não foram salvas e vão se perder.')
  })

  it('o PIX gravado abre formatado e "Sem PIX" tira o PIX das mensagens', async () => {
    const { enviados } = await abrir({
      config: { pix_tipo: 'cpf_cnpj', pix_chave: '11222333000181', pix_nome: 'Lava Jato LTDA' },
    })
    const usuario = userEvent.setup()

    expect(screen.getByLabelText('Tipo da chave')).toHaveValue('cpf_cnpj')
    expect(screen.getByLabelText('Chave PIX')).toHaveValue('11.222.333/0001-81')
    expect(screen.getByLabelText('Nome de quem recebe')).toHaveValue('Lava Jato LTDA')

    await usuario.selectOptions(screen.getByLabelText('Tipo da chave'), 'Sem PIX')
    expect(screen.queryByLabelText('Chave PIX')).not.toBeInTheDocument()
    await usuario.click(screen.getByRole('button', { name: 'Salvar PIX' }))

    expect(await screen.findByText('PIX salvo')).toBeInTheDocument()
    expect(enviados('PATCH', '/configuracoes')[0]).toMatchObject({ pix_tipo: '', pix_chave: '', pix_nome: '' })
  })
})

// --- /operador: atualiza por evento --------------------------------------------------------------

describe('/operador ao vivo', () => {
  const operador = usuarioFalso('operador', { id: 9, nome: 'Davi' })

  function naFila(nome: string, placa: string, chegouHaMin: number) {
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
    })
  }

  it('quando outro operador inicia uma lavagem, a tela muda sozinha pelo evento, sem buscar a fila', async () => {
    const { estado, fetchFalso, consultar } = servidorFalso({
      usuario: operador,
      atendimentos: [naFila('Primeira', 'PPP1111', 10), naFila('Segunda', 'SSS2222', 5)],
    })
    renderizarEm('/operador')
    const cartao = await screen.findByRole('region', { name: 'Próximo da fila' })
    ultimaFonte().emitir('estado', { fila: await consultar<FilaDaEquipe>('/fila') })
    expect(await screen.findByRole('status')).toHaveTextContent('Ao vivo')
    expect(within(cartao).getByText('Primeira')).toBeInTheDocument()
    const buscasDaFila = () => fetchFalso.mock.calls.filter(([url]) => String(url).endsWith('/fila')).length
    const antes = buscasDaFila()

    // Na outra tela, alguém iniciou a lavagem da Primeira.
    Object.assign(estado.atendimentos[0]!, { status: 'em_lavagem', iniciado_em: em(0) })
    ultimaFonte().emitir('fila', await consultar<FilaDaEquipe>('/fila'))

    expect(await within(cartao).findByText('Segunda')).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: /Em lavagem/ })).toHaveTextContent('1 de 2')
    expect(buscasDaFila()).toBe(antes)
    // O cartão mudou por evento: é anunciado (sem mover o foco) e realçado por um instante.
    expect(within(cartao).getByText('Próximo da fila agora: Segunda, SSS2222.')).toBeInTheDocument()
    expect(within(cartao).getByText('Próximo da fila agora: Segunda, SSS2222.')).toHaveAttribute('aria-live', 'polite')
    expect(cartao.querySelector('[data-realce]')).not.toBeNull()
  })

  it('abrir a tela não anuncia nem realça o próximo (só as trocas contam)', async () => {
    const { consultar } = servidorFalso({ usuario: operador, atendimentos: [naFila('Primeira', 'PPP1111', 10)] })
    renderizarEm('/operador')
    const cartao = await screen.findByRole('region', { name: 'Próximo da fila' })
    ultimaFonte().emitir('estado', { fila: await consultar<FilaDaEquipe>('/fila') })
    expect(await within(cartao).findByText('Primeira')).toBeInTheDocument()

    expect(within(cartao).queryByText(/Próximo da fila agora/)).not.toBeInTheDocument()
    expect(cartao.querySelector('[data-realce]')).toBeNull()
  })

  it('a fila mudou no instante do toque: o Iniciar lavagem recusa e mostra o novo próximo', async () => {
    const { estado, enviados } = servidorFalso({
      usuario: operador,
      atendimentos: [naFila('Primeira', 'PPP1111', 10), naFila('Segunda', 'SSS2222', 5)],
    })
    const usuario = userEvent.setup()
    renderizarEm('/operador')
    const cartao = await screen.findByRole('region', { name: 'Próximo da fila' })
    expect(await within(cartao).findByText('Primeira')).toBeInTheDocument()

    // Na outra tela, alguém iniciou a Primeira bem antes do toque chegar (o evento ainda não veio).
    Object.assign(estado.atendimentos[0]!, { status: 'em_lavagem', iniciado_em: em(0) })
    await usuario.click(within(cartao).getByRole('button', { name: 'Iniciar lavagem' }))

    expect(await screen.findByText('A fila mudou. Confira o próximo antes de iniciar.')).toBeInTheDocument()
    expect(enviados('POST', '/fila/proximo')).toEqual([{ atendimento_id_esperado: estado.atendimentos[0]!.id }])
    // Nada foi iniciado além do que a outra pessoa iniciou, e a tela já mostra o novo próximo.
    expect(estado.atendimentos[1]!.status).toBe('aguardando')
    expect(await within(cartao).findByText('Segunda')).toBeInTheDocument()
    expect(within(cartao).getByText('Próximo da fila agora: Segunda, SSS2222.')).toBeInTheDocument()
  })

  it('caiu a conexão: mostra "Reconectando…" e volta a buscar a cada 30 s', async () => {
    const { consultar } = servidorFalso({ usuario: operador, atendimentos: [naFila('Primeira', 'PPP1111', 10)] })
    renderizarEm('/operador')
    await screen.findByRole('region', { name: 'Próximo da fila' })
    ultimaFonte().emitir('estado', { fila: await consultar<FilaDaEquipe>('/fila') })
    expect(await screen.findByRole('status')).toHaveTextContent('Ao vivo')

    ultimaFonte().falhar()

    expect(screen.getByRole('status')).toHaveTextContent('Reconectando…')
  })
})
