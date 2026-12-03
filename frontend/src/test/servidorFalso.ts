/**
 * Servidor falso em memória para os testes de agendamento, perfil e operação.
 *
 * Diferente de respostas fixas, ele guarda estado e responde como a API real DEPOIS de cada
 * ação: agendar ocupa a vaga (a grade seguinte mostra uma vaga a menos), o check-in muda o status,
 * `avisar_whatsapp` grava o consentimento na conta, o cancelamento libera o pedido. Assim o teste
 * não depende da ordem nem da velocidade das requisições (regra do CONTRIBUTING).
 *
 * Só cobre as regras que as telas mostram; as regras completas são testadas no backend.
 * O tempo previsto (seção 8) usa a mesma fórmula de `calcular_previsao` e as mesmas pendências
 * do PATCH /configuracoes. O PIX (seção 13) usa as mesmas regras de lib/pix.ts, e GET /mensagens
 * devolve só as do pedido ativo do cliente (o tempo real vem do EventSource falso).
 */

import { vi } from 'vitest'
import type {
  Atendimento,
  Configuracoes,
  MotivoDaFila,
  Pendencia,
  Previsto,
  Servico,
  StatusAtendimento,
} from '@/lib/agenda'
import { hojeEmRecife, somarDias } from '@/lib/agenda'
import type { Usuario } from '@/lib/auth'
import { ehTipoPix, normalizarChave, validarChave, validarNomeDoPix } from '@/lib/pix'
import { validarPeriodo, type Periodo, type Relatorio } from '@/lib/relatorios'
import type { AtendimentoComHistorico, Aviso, MudancaDeConfiguracao } from '@/lib/historico'
import type { MensagemDoBot } from '@/lib/tempo-real'
import { respostaJson, usuarioFalso } from '@/test/renderizar'

/** Quarta, 10/03/2027, 09:00 em Recife. */
export const AGORA = new Date('2027-03-10T12:00:00Z')
export const HOJE = '2027-03-10'
export const AMANHA = '2027-03-11'

/** Fixa só o Date (o userEvent e os timers do React continuam reais). */
export function fixarRelogio(agora: Date = AGORA) {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(agora)
}

export const SERVICOS: Servico[] = [
  { id: 1, nome: 'Lavagem simples', descricao: 'Externa com secagem', preco_centavos: 3000, duracao_min: 30, ativo: true, ordem: 1 },
  { id: 2, nome: 'Lavagem completa', descricao: 'Externa, aspiração e painel', preco_centavos: 5000, duracao_min: 60, ativo: true, ordem: 2 },
  { id: 3, nome: 'Completa com cera', descricao: 'Completa mais enceramento', preco_centavos: 8000, duracao_min: 90, ativo: true, ordem: 3 },
]

/** O texto "iniciou" de config/mensagens-bot.json (o admin recebe para a prévia do PIX). */
export const MODELO_INICIOU =
  'Olá, {nome}! A lavagem do seu {modelo} ({placa}) foi iniciada e está em andamento. {previsao}\n{pix}'

export const CONFIGURACOES: Configuracoes = {
  vagas: 2,
  tolerancia_min: 15,
  previsao_ativa: false,
  abertura: '08:00',
  fechamento: '18:00',
  intervalo_min: 30,
  dias_semana: [1, 2, 3, 4, 5, 6],
  antecedencia_min: 30,
  horizonte_dias: 30,
}

const OCUPAM_VAGA: StatusAtendimento[] = ['agendado', 'aguardando', 'em_lavagem', 'concluido', 'entregue']

let proximoId = 100
let proximaMensagem = 5000

/** O texto "entrega" de config/mensagens-bot.json, montado como a API (datas em Recife). */
export const MODELO_ENTREGA =
  'Olá, {nome}! 🚗✨\nSeu {modelo} ({placa}) está pronto e já foi entregue.\n\nLavagem realizada: {tipo_lavagem}\nChegada: {data_entrada}\nEntrega: {data_saida}\n\nObrigado pela preferência e volte sempre!'

function dataHoraEmRecife(iso: string | null): string {
  if (!iso) return ''
  const partes = Object.fromEntries(
    new Intl.DateTimeFormat('pt-BR', {
      timeZone: 'America/Recife',
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
    })
      .formatToParts(new Date(iso))
      .map((p) => [p.type, p.value]),
  )
  return `${partes.day}/${partes.month}/${partes.year} - ${partes.hour}:${partes.minute}`
}

function agradecimento(a: Atendimento): string {
  const valores: Record<string, string> = {
    nome: a.nome_cliente,
    modelo: a.modelo,
    placa: a.placa,
    tipo_lavagem: a.servico_nome,
    data_entrada: dataHoraEmRecife(a.chegada_em),
    data_saida: dataHoraEmRecife(a.entregue_em),
  }
  return MODELO_ENTREGA.replace(/\{(\w+)\}/g, (inteira, nome: string) => valores[nome] ?? inteira)
}

export function atendimentoFalso(extra: Partial<Atendimento> = {}): Atendimento {
  const id = extra.id ?? proximoId++
  return {
    id,
    origem: 'app',
    nome_cliente: 'Ana Lima',
    celular: '+5581999999999',
    whatsapp_consentimento: false,
    placa: 'ABC1D23',
    modelo: 'Gol',
    servico_id: 1,
    servico_nome: 'Lavagem simples',
    preco_centavos: 3000,
    duracao_min: 30,
    data_agendada: AMANHA,
    horario_agendado: '10:00',
    agendado_para: null,
    status: 'agendado',
    cliente_novo: null,
    chegada_em: null,
    iniciado_em: null,
    concluido_em: null,
    cancelado_em: null,
    nao_compareceu_em: null,
    entregue_em: null,
    forma_pagamento: null,
    criado_em: '2027-03-09T12:00:00+00:00',
    ...extra,
  }
}

/** N da prioridade (`prioridade_n`) da API falsa, o padrão da tabela 9.2. */
export const PRIORIDADE_N = 2

/**
 * A mesma regra de `calcular_ordem_da_fila` (backend/app/modulos/fila/ordem.py), simulando as
 * próximas escolhas. O backend tem os testes completos; aqui ela só precisa dar a mesma ordem.
 */
export function ordemDaFila(atendimentos: Atendimento[], hoje: string): { a: Atendimento; motivo: MotivoDaFila }[] {
  const chave = (a: Atendimento) => `${a.chegada_em ?? ''}#${String(a.id).padStart(8, '0')}`
  const base = atendimentos.filter((a) => a.status === 'aguardando').sort((x, y) => chave(x).localeCompare(chave(y)))
  const novos = base.filter((a) => a.cliente_novo)
  const antigos = base.filter((a) => !a.cliente_novo)
  const diaDe = (iso: string) =>
    new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Recife', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date(iso))
  const iniciadosHoje = atendimentos
    .filter((a) => a.iniciado_em && diaDe(a.iniciado_em) === hoje)
    .sort((x, y) => `${y.iniciado_em}#${String(y.id).padStart(8, '0')}`.localeCompare(`${x.iniciado_em}#${String(x.id).padStart(8, '0')}`))
  let seguidos = 0
  for (const a of iniciadosHoje) {
    if (!a.cliente_novo) break
    seguidos++
  }
  const ordem: { a: Atendimento; motivo: MotivoDaFila }[] = []
  while (novos.length || antigos.length) {
    if (antigos.length && (!novos.length || seguidos >= PRIORIDADE_N)) {
      ordem.push({ a: antigos.shift()!, motivo: novos.length ? 'vez_dos_antigos' : 'ordem_de_chegada' })
      seguidos = 0
    } else {
      const novo = novos.shift()!
      const passou = antigos.length > 0 && chave(antigos[0]!) < chave(novo)
      ordem.push({ a: novo, motivo: passou ? 'primeira_visita' : 'ordem_de_chegada' })
      seguidos++
    }
  }
  return ordem
}

/** Arredonda para cima em blocos de 5 min, como `arredondar_para_cima`. */
function arredondar(ms: number): number {
  const bloco = 5 * 60_000
  return Math.ceil(ms / bloco) * bloco
}

function isoSemMs(ms: number): string {
  return new Date(ms).toISOString().replace(/\.\d{3}Z$/, '+00:00')
}

/** A mesma simulação das vagas de `calcular_previsao` (backend/app/modulos/fila/previsao.py). */
export function previsoesFalsas(
  ordem: Atendimento[],
  lavando: Atendimento[],
  duracao: (a: Atendimento) => number,
  agora: number,
  vagas: number,
): Map<number, Previsto> {
  const resultado = new Map<number, Previsto>()
  const livres: number[] = []
  for (const a of lavando) {
    const fim = new Date(a.iniciado_em!).getTime() + duracao(a) * 60_000
    if (fim < agora) {
      resultado.set(a.id, { previsto: null, atrasado: true })
      livres.push(agora + 5 * 60_000)
    } else {
      resultado.set(a.id, { previsto: isoSemMs(arredondar(fim)), atrasado: false })
      livres.push(fim)
    }
  }
  while (livres.length < vagas) livres.push(agora)
  livres.sort((x, y) => x - y)
  while (livres.length > vagas) livres.shift()
  for (const a of ordem) {
    livres.sort((x, y) => x - y)
    const termino = livres.shift()! + duracao(a) * 60_000
    resultado.set(a.id, { previsto: isoSemMs(arredondar(termino)), atrasado: false })
    livres.push(termino)
  }
  return resultado
}

type Opcoes = {
  usuario?: Usuario
  /** Configurações iniciais (o padrão é CONFIGURACOES, com a previsão desligada). */
  config?: Partial<Configuracoes>
  /** Tipos de lavagem (o padrão é SERVICOS); o admin vê também os inativos. */
  servicos?: Servico[]
  atendimentos?: Atendimento[]
  /** Vagas já tomadas por outras pessoas: {"2027-03-11 10:00": 2}. */
  ocupados?: Record<string, number>
  /** Placas com lavagem concluída antes: no check-in viram "Retorno" (cliente antigo). */
  jaVieram?: string[]
  /** Vagas de lavagem (D8); o padrão é o das configurações (2). */
  vagas?: number
  /** O chat do bot, de todos os atendimentos (GET /mensagens filtra pelo do cliente). */
  mensagens?: MensagemDoBot[]
  /** GET /relatorios (admin): o corpo de cada período; o padrão é um período sem atendimentos. */
  relatorio?: (periodo: Periodo) => Relatorio | Response
  /** Equipe para GET /usuarios?papel= (admin): operadores e administradores. */
  equipe?: Usuario[]
  /** GET /historico/atendimentos/{id}: eventos e avisos de cada atendimento. */
  linhaDoTempo?: Record<number, Pick<AtendimentoComHistorico, 'eventos' | 'avisos'>>
  /** GET /historico/configuracoes: as mudanças, a mais recente primeiro. */
  mudancas?: MudancaDeConfiguracao[]
  /** GET /historico/notificacoes: os avisos, o mais recente primeiro. */
  avisos?: Aviso[]
}

type Corpo = Record<string, unknown>

/** Um relatório de GET /relatorios: o período inteiro com zeros, mais o que vier em `extra`. */
export function relatorioFalso(periodo: Periodo, extra: Partial<Relatorio> = {}): Relatorio {
  const dias: string[] = []
  for (let d = periodo.de; d <= periodo.ate; d = somarDias(d, 1)) dias.push(d)
  const vazio = { media: null, mediana: null }
  return {
    ...periodo,
    totais: { faturamento_centavos: 0, atendimentos: 0, ticket_medio_centavos: 0 },
    por_dia: dias.map((data) => ({ data, faturamento_centavos: 0, atendimentos: 0 })),
    por_tipo: [],
    por_forma: (['pix', 'dinheiro', 'debito', 'credito'] as const).map((forma) => ({
      forma,
      atendimentos: 0,
      faturamento_centavos: 0,
    })),
    tempos_min: { espera: vazio, lavagem: vazio, permanencia: vazio },
    por_operador: [],
    ...extra,
  }
}

function erro(status: number, codigo: string, mensagem: string): Response {
  return respostaJson(status, { erro: { codigo, mensagem } })
}

function minutos(h: string): number {
  const [a = 0, b = 0] = h.split(':').map(Number)
  return a * 60 + b
}

function hhmm(total: number): string {
  return `${String(Math.floor(total / 60)).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`
}

export function servidorFalso(opcoes: Opcoes = {}) {
  const estado = {
    usuario: opcoes.usuario ?? usuarioFalso('cliente', { whatsapp_consentimento: false }),
    atendimentos: [...(opcoes.atendimentos ?? [])],
    ocupados: { ...(opcoes.ocupados ?? {}) },
    jaVieram: new Set(opcoes.jaVieram ?? []),
    config: {
      ...CONFIGURACOES,
      pix_chave: '',
      pix_tipo: '',
      pix_nome: '',
      modelo_iniciou: MODELO_INICIOU,
      ...(opcoes.vagas ? { vagas: opcoes.vagas } : {}),
      ...opcoes.config,
    } as Configuracoes,
    mensagens: [...(opcoes.mensagens ?? [])],
    servicos: (opcoes.servicos ?? SERVICOS).map((s) => ({ ...s })),
    /** Chamado no início de cada requisição: simula outra pessoa agindo ao mesmo tempo. */
    antes: null as null | ((metodo: string, caminho: string) => void),
  }

  function livres(dia: string, horario: string): number {
    const meus = estado.atendimentos.filter(
      (a) => a.data_agendada === dia && a.horario_agendado === horario && OCUPAM_VAGA.includes(a.status),
    ).length
    return CONFIGURACOES.vagas - meus - (estado.ocupados[`${dia} ${horario}`] ?? 0)
  }

  function grade(dia: string) {
    const agora = new Date()
    const horaAgora = minutos(
      new Intl.DateTimeFormat('pt-BR', { timeZone: 'America/Recife', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(agora),
    )
    const horarios: { horario: string; vagas_livres: number }[] = []
    for (let m = minutos(CONFIGURACOES.abertura); m < minutos(CONFIGURACOES.fechamento); m += CONFIGURACOES.intervalo_min) {
      if (dia === HOJE && m < horaAgora + CONFIGURACOES.antecedencia_min) continue
      horarios.push({ horario: hhmm(m), vagas_livres: Math.max(0, livres(dia, hhmm(m))) })
    }
    return { data: dia, capacidade: CONFIGURACOES.vagas, horarios, motivo: null }
  }

  function pendencias(vagas: number, servicos: Servico[] = estado.servicos): Pendencia[] {
    const lista: Pendencia[] = []
    if (vagas < 1) lista.push({ campo: 'vagas', mensagem: 'Informe quantos carros são lavados ao mesmo tempo' })
    for (const s of servicos) {
      if (s.ativo && s.duracao_min === null) {
        lista.push({ campo: `servicos.${s.id}.duracao_min`, mensagem: `Informe o tempo da ${s.nome}` })
      }
    }
    return lista
  }

  function configVisivel() {
    const {
      pendencias_previsao: _,
      prioridade_n,
      pix_chave,
      pix_tipo,
      pix_nome,
      modelo_iniciou,
      whatsapp_avisos,
      whatsapp_modo,
      ...base
    } = estado.config
    void _
    const comN = { ...base, prioridade_n: prioridade_n ?? PRIORIDADE_N }
    if (estado.usuario.papel === 'operador') return comN
    if (estado.usuario.papel === 'admin') {
      return {
        ...comN,
        pendencias_previsao: pendencias(base.vagas),
        pix_chave,
        pix_tipo,
        pix_nome,
        modelo_iniciou,
        // Avisos por WhatsApp (seção 12): início e conclusão ligados, entrega desligada.
        whatsapp_avisos: whatsapp_avisos ?? ['iniciou', 'concluiu'],
        whatsapp_modo: whatsapp_modo ?? 'console',
      }
    }
    return base
  }

  /** As mesmas regras de `_pix_novo`: junta o enviado com o gravado; 422 no campo certo. */
  function pixNovo(corpo: Corpo): Response | Pick<Configuracoes, 'pix_chave' | 'pix_tipo' | 'pix_nome'> {
    const texto = (chave: 'pix_chave' | 'pix_tipo' | 'pix_nome') =>
      (typeof corpo[chave] === 'string' ? (corpo[chave] as string) : (estado.config[chave] ?? '')).trim()
    let chave = texto('pix_chave')
    const tipo = texto('pix_tipo')
    let nome = texto('pix_nome')
    const erros: { campo: string; mensagem: string }[] = []
    if (tipo && !ehTipoPix(tipo)) erros.push({ campo: 'body.pix_tipo', mensagem: 'Escolha o tipo da chave PIX' })
    else if (chave) {
      if (!ehTipoPix(tipo)) erros.push({ campo: 'body.pix_tipo', mensagem: 'Escolha o tipo da chave PIX' })
      else {
        const problema = validarChave(tipo, chave)
        if (problema) erros.push({ campo: 'body.pix_chave', mensagem: problema })
        else chave = normalizarChave(tipo, chave)
      }
      const problemaNome = validarNomeDoPix(nome)
      if (problemaNome) erros.push({ campo: 'body.pix_nome', mensagem: problemaNome })
      else nome = nome.replace(/\s+/g, ' ')
    }
    if (erros.length) {
      return respostaJson(422, { erro: { codigo: 'dados_invalidos', mensagem: 'Confira os dados enviados', detalhes: erros } })
    }
    return { pix_chave: chave, pix_tipo: tipo, pix_nome: nome }
  }

  /** Como a API: atual do tipo, cópia do atendimento como reserva. */
  function duracao(a: Atendimento): number {
    return estado.servicos.find((s) => s.id === a.servico_id)?.duracao_min ?? a.duracao_min ?? 0
  }

  function precoDe(a: Atendimento): number {
    return a.preco_centavos ?? SERVICOS.find((s) => s.id === a.servico_id)?.preco_centavos ?? 0
  }

  function ativoDoCliente() {
    return estado.atendimentos.find(
      (a) => a.origem === 'app' && ['agendado', 'aguardando', 'em_lavagem', 'concluido'].includes(a.status),
    )
  }

  function responder(metodo: string, url: URL, corpo: Corpo): Response {
    const caminho = url.pathname.replace('/api/v1', '')
    const chave = `${metodo} ${caminho}`
    const agora = new Date().toISOString().replace(/\.\d{3}Z$/, '+00:00')

    if (chave === 'GET /sessoes/atual') return respostaJson(200, { autenticado: true, usuario: estado.usuario })
    if (chave === 'GET /usuarios/eu') return respostaJson(200, estado.usuario)
    if (chave === 'PATCH /usuarios/eu') {
      const celular = typeof corpo.celular === 'string' ? `+55${corpo.celular}` : estado.usuario.celular
      estado.usuario = {
        ...estado.usuario,
        ...(typeof corpo.nome === 'string' ? { nome: corpo.nome } : {}),
        ...(typeof corpo.whatsapp_consentimento === 'boolean'
          ? { whatsapp_consentimento: corpo.whatsapp_consentimento }
          : {}),
        celular,
      }
      return respostaJson(200, estado.usuario)
    }
    if (chave === 'GET /servicos') {
      const todos = url.searchParams.get('incluir_inativos') === 'true' && estado.usuario.papel === 'admin'
      return respostaJson(200, { itens: estado.servicos.filter((s) => todos || s.ativo) })
    }
    if (chave === 'GET /configuracoes') return respostaJson(200, configVisivel())
    if (chave === 'PATCH /configuracoes') {
      if (estado.usuario.papel !== 'admin') return erro(403, 'sem_permissao', 'Você não tem permissão')
      const vagas = typeof corpo.vagas === 'number' ? corpo.vagas : estado.config.vagas
      if (!Number.isInteger(vagas) || vagas < 1 || vagas > 20) {
        return respostaJson(422, {
          erro: {
            codigo: 'dados_invalidos',
            mensagem: 'Confira os dados enviados',
            detalhes: [{ campo: 'body.vagas', mensagem: 'Input should be less than or equal to 20' }],
          },
        })
      }
      // Como a API: tudo numa transação. Qualquer tempo inválido → 422 e nada é gravado.
      const duracoes = (corpo.duracoes ?? {}) as Record<string, unknown>
      const invalidos = Object.entries(duracoes)
        .filter(([id, min]) => !estado.servicos.some((s) => s.id === Number(id)) || typeof min !== 'number' || min < 5 || min > 240)
        .map(([id]) => ({ campo: `body.duracoes.${id}`, mensagem: 'Informe de 5 a 240 minutos' }))
      if (invalidos.length) {
        return respostaJson(422, { erro: { codigo: 'dados_invalidos', mensagem: 'Confira os dados enviados', detalhes: invalidos } })
      }
      const tentativa = estado.servicos.map((s) =>
        String(s.id) in duracoes ? { ...s, duracao_min: duracoes[String(s.id)] as number } : s,
      )
      if (corpo.previsao_ativa === true && pendencias(vagas, tentativa).length) {
        return respostaJson(422, {
          erro: {
            codigo: 'previsao_incompleta',
            mensagem: 'Para mostrar o tempo previsto, preencha o que falta',
            detalhes: pendencias(vagas, tentativa),
          },
        })
      }
      if ('prioridade_n' in corpo) {
        const n = corpo.prioridade_n
        if (typeof n !== 'number' || !Number.isInteger(n) || n < 1 || n > 10) {
          return respostaJson(422, {
            erro: {
              codigo: 'dados_invalidos',
              mensagem: 'Confira os dados enviados',
              detalhes: [{ campo: 'body.prioridade_n', mensagem: 'Input should be less than or equal to 10' }],
            },
          })
        }
        estado.config = { ...estado.config, prioridade_n: n }
      }
      const pix = 'pix_chave' in corpo || 'pix_tipo' in corpo || 'pix_nome' in corpo ? pixNovo(corpo) : {}
      if (pix instanceof Response) return pix
      estado.servicos = tentativa
      estado.config = {
        ...estado.config,
        ...pix,
        vagas,
        ...(Array.isArray(corpo.whatsapp_avisos)
          ? { whatsapp_avisos: corpo.whatsapp_avisos as NonNullable<Configuracoes['whatsapp_avisos']> }
          : {}),
        ...(typeof corpo.previsao_ativa === 'boolean' ? { previsao_ativa: corpo.previsao_ativa } : {}),
      }
      return respostaJson(200, configVisivel())
    }
    if (chave === 'GET /relatorios') {
      if (estado.usuario.papel !== 'admin') return erro(403, 'sem_permissao', 'Você não tem permissão')
      const de = url.searchParams.get('de') ?? HOJE
      const ate = url.searchParams.get('ate') ?? de
      const problema = validarPeriodo({ de, ate })
      if (problema) return erro(422, 'dados_invalidos', problema)
      const relatorio = opcoes.relatorio?.({ de, ate }) ?? relatorioFalso({ de, ate })
      return relatorio instanceof Response ? relatorio : respostaJson(200, relatorio)
    }
    const servico = caminho.match(/^\/servicos\/(\d+)$/)
    if (metodo === 'PATCH' && servico) {
      if (estado.usuario.papel !== 'admin') return erro(403, 'sem_permissao', 'Você não tem permissão')
      const alvo = estado.servicos.find((s) => s.id === Number(servico[1]))
      if (!alvo) return erro(404, 'nao_encontrado', 'Tipo de lavagem não encontrado')
      const min = corpo.duracao_min
      if (typeof min !== 'number' || min < 5 || min > 240) {
        return respostaJson(422, {
          erro: {
            codigo: 'dados_invalidos',
            mensagem: 'Confira os dados enviados',
            detalhes: [{ campo: 'body.duracao_min', mensagem: 'Informe de 5 a 240 minutos' }],
          },
        })
      }
      alvo.duracao_min = min
      return respostaJson(200, alvo)
    }
    if (chave === 'GET /horarios-disponiveis') return respostaJson(200, grade(url.searchParams.get('data') ?? ''))

    if (chave === 'GET /atendimentos') {
      const data = url.searchParams.get('data')
      if (estado.usuario.papel === 'cliente') {
        const meus = [...estado.atendimentos].filter((a) => a.origem === 'app').reverse()
        return respostaJson(200, { itens: meus })
      }
      return respostaJson(200, { itens: estado.atendimentos.filter((a) => !data || a.data_agendada === data) })
    }

    if (chave === 'POST /atendimentos') {
      const servico = SERVICOS.find((s) => s.id === corpo.servico_id) ?? SERVICOS[0]!
      const copia = { servico_id: servico.id, servico_nome: servico.nome, duracao_min: servico.duracao_min }
      if ('nome' in corpo) {
        const novo = atendimentoFalso({
          ...copia,
          origem: 'balcao',
          nome_cliente: String(corpo.nome),
          placa: String(corpo.placa),
          modelo: String(corpo.modelo),
          celular: typeof corpo.celular === 'string' ? `+55${corpo.celular}` : null,
          whatsapp_consentimento: corpo.consentimento_whatsapp === true,
          preco_centavos: null,
          data_agendada: HOJE,
          horario_agendado: null,
          status: 'aguardando',
          chegada_em: agora,
          cliente_novo: !estado.jaVieram.has(String(corpo.placa)),
          criado_em: agora,
        })
        estado.atendimentos.push(novo)
        return respostaJson(201, novo)
      }
      if (ativoDoCliente()) return erro(409, 'pedido_ativo', 'Você já tem uma lavagem marcada')
      const dia = String(corpo.data)
      const horario = String(corpo.horario)
      if (livres(dia, horario) <= 0) return erro(409, 'horario_lotado', 'Esse horário acabou de lotar. Escolha outro')
      if (corpo.avisar_whatsapp === true) estado.usuario = { ...estado.usuario, whatsapp_consentimento: true }
      const novo = atendimentoFalso({
        ...copia,
        preco_centavos: servico.preco_centavos,
        nome_cliente: estado.usuario.nome,
        placa: String(corpo.placa),
        modelo: String(corpo.modelo),
        whatsapp_consentimento: estado.usuario.whatsapp_consentimento,
        data_agendada: dia,
        horario_agendado: horario,
        criado_em: agora,
      })
      estado.atendimentos.push(novo)
      return respostaJson(201, novo)
    }

    if (chave === 'GET /fila') {
      const ordem = ordemDaFila(estado.atendimentos, HOJE)
      const emLavagem = estado.atendimentos
        .filter((a) => a.status === 'em_lavagem')
        .sort((x, y) => (x.iniciado_em ?? '').localeCompare(y.iniciado_em ?? ''))
      const ligada = estado.config.previsao_ativa
      const previsoes = ligada
        ? previsoesFalsas(ordem.map((o) => o.a), emLavagem, duracao, Date.now(), estado.config.vagas)
        : new Map<number, Previsto>()
      const campos = (id: number): Previsto => previsoes.get(id) ?? { previsto: null, atrasado: null }
      if (estado.usuario.papel === 'cliente') {
        const meu = ativoDoCliente()
        const posicao = meu ? ordem.findIndex((o) => o.a.id === meu.id) : -1
        const minha = meu ? campos(meu.id) : null
        return respostaJson(200, {
          visao: 'cliente',
          meu: meu
            ? {
                atendimento_id: meu.id,
                status: meu.status,
                posicao: posicao >= 0 ? posicao + 1 : null,
                ...minha,
                minutos_restantes: minha?.previsto
                  ? Math.max(0, Math.ceil((new Date(minha.previsto).getTime() - Date.now()) / 60_000))
                  : null,
              }
            : null,
          previsao_ativa: ligada,
        })
      }
      return respostaJson(200, {
        visao: 'equipe',
        previsao_ativa: ligada,
        ordem: ordem.map((o, i) => ({ posicao: i + 1, motivo: o.motivo, atendimento: o.a, ...campos(o.a.id) })),
        em_lavagem: emLavagem.map((a) => ({ ...a, ...campos(a.id) })),
        // Como a API: todo pronto de qualquer dia, com o valor a cobrar (D16: só na entrega).
        concluidos: estado.atendimentos
          .filter((a) => a.status === 'concluido')
          .sort((x, y) => (y.concluido_em ?? '').localeCompare(x.concluido_em ?? ''))
          .map((a) => ({ ...a, valor_a_cobrar_centavos: precoDe(a) })),
        vagas: estado.config.vagas,
        prioridade_n: PRIORIDADE_N,
      })
    }

    if (chave === 'POST /fila/proximo') {
      const primeiro = ordemDaFila(estado.atendimentos, HOJE)[0]
      if (!primeiro) return erro(409, 'fila_vazia', 'Ninguém está esperando na fila')
      // Como a API: o carro que o operador viu precisa ainda ser o primeiro.
      const esperado = corpo.atendimento_id_esperado
      if (typeof esperado === 'number' && esperado !== primeiro.a.id) {
        return erro(409, 'status_mudou', 'A fila mudou. Confira o próximo antes de iniciar')
      }
      const ocupadas = estado.atendimentos.filter((a) => a.status === 'em_lavagem').length
      if (ocupadas >= estado.config.vagas) {
        return erro(409, 'vagas_cheias', `Todas as vagas estão ocupadas (${ocupadas} de ${estado.config.vagas})`)
      }
      Object.assign(primeiro.a, { status: 'em_lavagem', iniciado_em: agora })
      return respostaJson(200, primeiro.a)
    }

    const status = caminho.match(/^\/atendimentos\/(\d+)\/status$/)
    if (metodo === 'PATCH' && status) {
      const alvo = estado.atendimentos.find((a) => a.id === Number(status[1]))
      if (!alvo) return erro(404, 'nao_encontrado', 'Atendimento não encontrado')
      if (corpo.status_atual && corpo.status_atual !== alvo.status) {
        return erro(409, 'status_mudou', 'Outra pessoa já mudou este atendimento')
      }
      const para = corpo.status as StatusAtendimento
      if (para === 'entregue') {
        if (estado.usuario.papel === 'cliente') return erro(403, 'sem_permissao', 'Você não tem permissão para isso')
        if (alvo.status !== 'concluido') {
          return erro(409, 'transicao_invalida', 'Só dá para entregar um carro que está pronto')
        }
        const forma = corpo.forma_pagamento
        if (!['pix', 'dinheiro', 'debito', 'credito'].includes(String(forma))) {
          return erro(422, 'pagamento_obrigatorio', 'Escolha a forma de pagamento: PIX, dinheiro, débito ou crédito')
        }
        Object.assign(alvo, { status: 'entregue', entregue_em: agora, forma_pagamento: forma })
        const mensagem: MensagemDoBot = {
          id: proximaMensagem++,
          atendimento_id: alvo.id,
          tipo: 'entrega',
          texto: agradecimento(alvo),
          criado_em: agora,
          pix: null,
          com_pix: false,
          retirada: false,
        }
        estado.mensagens.push(mensagem)
        return respostaJson(200, { ...alvo, mensagem_entrega: alvo.origem === 'balcao' ? mensagem.texto : null })
      }
      if (para === 'concluido' && alvo.status === 'entregue') {
        // Desfazer a entrega, como a API: até 2 min; retira o agradecimento do chat.
        const passou = alvo.entregue_em ? Date.now() - new Date(alvo.entregue_em).getTime() : Infinity
        if (passou > 2 * 60_000) {
          return erro(409, 'desfazer_indisponivel', 'Não dá mais para desfazer: já passaram 2 minutos desde a entrega')
        }
        Object.assign(alvo, { status: 'concluido', entregue_em: null, forma_pagamento: null })
        const ultima = [...estado.mensagens].reverse().find((m) => m.atendimento_id === alvo.id && m.tipo === 'entrega' && !m.retirada)
        if (ultima) Object.assign(ultima, { retirada: true, texto: null })
        return respostaJson(200, alvo)
      }
      if (para === 'em_lavagem') {
        // Só o desfazer do "Concluir", como a API: até 2 min depois e antes da entrega.
        const passou = alvo.concluido_em ? Date.now() - new Date(alvo.concluido_em).getTime() : Infinity
        if (alvo.status !== 'concluido' || passou > 2 * 60_000) {
          return erro(409, 'desfazer_indisponivel', 'Não dá mais para desfazer: já passaram 2 minutos desde a conclusão')
        }
        Object.assign(alvo, { status: 'em_lavagem', concluido_em: null })
        return respostaJson(200, alvo)
      }
      if (para === 'aguardando' && alvo.status === 'em_lavagem') {
        // Desfazer o "Iniciar lavagem", como a API: até 2 min, volta com a mesma chegada.
        const passou = alvo.iniciado_em ? Date.now() - new Date(alvo.iniciado_em).getTime() : Infinity
        if (passou > 2 * 60_000) {
          return erro(409, 'desfazer_indisponivel', 'Não dá mais para desfazer: já passaram 2 minutos desde o início da lavagem')
        }
        Object.assign(alvo, { status: 'aguardando', iniciado_em: null })
        return respostaJson(200, alvo)
      }
      if (para === 'concluido' && alvo.status !== 'em_lavagem') {
        return erro(409, 'transicao_invalida', 'Só dá para concluir um carro que está sendo lavado')
      }
      if (para === 'agendado') {
        // Desfazer o "Chegou": como a API, só agendamento do app e até 2 min depois da chegada.
        const passou = alvo.chegada_em ? Date.now() - new Date(alvo.chegada_em).getTime() : Infinity
        if (alvo.origem !== 'app' || alvo.status !== 'aguardando' || passou > 2 * 60_000) {
          return erro(409, 'desfazer_indisponivel', 'Não dá mais para desfazer: já passaram 2 minutos desde a chegada')
        }
        Object.assign(alvo, { status: 'agendado', chegada_em: null, cliente_novo: null })
        return respostaJson(200, alvo)
      }
      alvo.status = para
      if (para === 'aguardando') Object.assign(alvo, { chegada_em: agora, cliente_novo: !estado.jaVieram.has(alvo.placa) })
      if (para === 'cancelado') alvo.cancelado_em = agora
      if (para === 'nao_compareceu') alvo.nao_compareceu_em = agora
      if (para === 'concluido') alvo.concluido_em = agora
      return respostaJson(200, alvo)
    }

    const remarcar = caminho.match(/^\/atendimentos\/(\d+)$/)
    if (metodo === 'PATCH' && remarcar) {
      const alvo = estado.atendimentos.find((a) => a.id === Number(remarcar[1]))
      if (!alvo) return erro(404, 'nao_encontrado', 'Atendimento não encontrado')
      if (livres(String(corpo.data), String(corpo.horario)) <= 0) {
        return erro(409, 'horario_lotado', 'Esse horário acabou de lotar. Escolha outro')
      }
      Object.assign(alvo, { data_agendada: corpo.data, horario_agendado: corpo.horario })
      return respostaJson(200, alvo)
    }

    if (chave === 'GET /mensagens') {
      if (estado.usuario.papel !== 'cliente') return erro(403, 'sem_permissao', 'Você não tem permissão')
      // Como a API: o ativo; sem ele, o último atendimento se foi entregue (até agendar de novo).
      const ultimo = [...estado.atendimentos].reverse().find((a) => a.origem === 'app')
      const meu = ativoDoCliente() ?? (ultimo?.status === 'entregue' ? ultimo : undefined)
      return respostaJson(200, { itens: meu ? estado.mensagens.filter((m) => m.atendimento_id === meu.id) : [] })
    }

    if (chave === 'GET /usuarios') {
      if (estado.usuario.papel !== 'admin') return erro(403, 'sem_permissao', 'Você não tem permissão')
      const papel = url.searchParams.get('papel')
      return respostaJson(200, { itens: (opcoes.equipe ?? []).filter((u) => !papel || u.papel === papel) })
    }
    if (chave === 'GET /historico/atendimentos') {
      // Como a API: período pelo dia do atendimento, filtros, o mais recente primeiro e paginado.
      if (estado.usuario.papel !== 'admin') return erro(403, 'sem_permissao', 'Você não tem permissão')
      const q = url.searchParams
      const de = q.get('de') ?? HOJE
      const ate = q.get('ate') ?? de
      const problema = validarPeriodo({ de, ate })
      if (problema) return erro(422, 'dados_invalidos', problema)
      const status = q.getAll('status')
      const servico = q.get('servico_id')
      const busca = (q.get('busca') ?? '').normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase()
      const placa = busca.toUpperCase().replace(/[^A-Z0-9]/g, '')
      const sem = (t: string) => t.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase()
      const todos = estado.atendimentos
        .filter((a) => a.data_agendada >= de && a.data_agendada <= ate)
        .filter((a) => !status.length || status.includes(a.status))
        .filter((a) => !servico || a.servico_id === Number(servico))
        .filter((a) => !busca || sem(a.nome_cliente).includes(busca) || (placa !== '' && a.placa.includes(placa)))
        .sort((x, y) => y.data_agendada.localeCompare(x.data_agendada) || y.id - x.id)
      const pagina = Number(q.get('pagina') ?? 1)
      const porPagina = Number(q.get('por_pagina') ?? 20)
      return respostaJson(200, {
        itens: todos.slice((pagina - 1) * porPagina, pagina * porPagina),
        total: todos.length,
        pagina,
        por_pagina: porPagina,
      })
    }
    if (chave === 'GET /historico/configuracoes' || chave === 'GET /historico/notificacoes') {
      if (estado.usuario.papel !== 'admin') return erro(403, 'sem_permissao', 'Você não tem permissão')
      const q = url.searchParams
      const de = q.get('de') ?? HOJE
      const ate = q.get('ate') ?? de
      const dia = (instante: string) => hojeEmRecife(new Date(instante))
      const lista: { em: string; status?: string; tipo?: string }[] =
        chave === 'GET /historico/configuracoes'
          ? (opcoes.mudancas ?? [])
          : (opcoes.avisos ?? []).map((a) => ({ ...a, em: a.criado_em }))
      const status = q.get('status')
      const tipo = q.get('tipo')
      const todos = lista
        .filter((i) => dia(i.em) >= de && dia(i.em) <= ate)
        .filter((i) => !status || i.status === status)
        .filter((i) => !tipo || i.tipo === tipo)
      const pagina = Number(q.get('pagina') ?? 1)
      const porPagina = Number(q.get('por_pagina') ?? 20)
      return respostaJson(200, {
        itens: todos.slice((pagina - 1) * porPagina, pagina * porPagina),
        total: todos.length,
        pagina,
        por_pagina: porPagina,
      })
    }
    const doHistorico = caminho.match(/^\/historico\/atendimentos\/(\d+)$/)
    if (metodo === 'GET' && doHistorico) {
      const alvo = estado.atendimentos.find((a) => a.id === Number(doHistorico[1]))
      if (!alvo) return erro(404, 'nao_encontrado', 'Atendimento não encontrado')
      return respostaJson(200, { ...alvo, eventos: [], avisos: [], ...opcoes.linhaDoTempo?.[alvo.id] })
    }

    if (chave === 'GET /health') return respostaJson(200, { status: 'ok' })
    return erro(404, 'nao_encontrado', `Rota falsa ausente: ${chave}`)
  }

  const fetchFalso = vi.fn(async (entrada: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(entrada), 'http://teste')
    const metodo = init?.method ?? 'GET'
    estado.antes?.(metodo, url.pathname.replace('/api/v1', ''))
    const corpo = init?.body ? (JSON.parse(String(init.body)) as Corpo) : {}
    return responder(metodo, url, corpo)
  })
  vi.stubGlobal('fetch', fetchFalso)

  /** Corpos JSON enviados para "MÉTODO /caminho" (sem a query). */
  function enviados(metodo: string, caminho: string | RegExp): Corpo[] {
    return fetchFalso.mock.calls
      .filter(([entrada, init]) => {
        const p = new URL(String(entrada), 'http://teste').pathname.replace('/api/v1', '')
        return (init?.method ?? 'GET') === metodo && (typeof caminho === 'string' ? p === caminho : caminho.test(p))
      })
      .map(([, init]) => (init?.body ? (JSON.parse(String(init.body)) as Corpo) : {}))
  }

  /** O corpo que a API falsa daria agora para "GET /caminho": o que um evento do tempo real traria. */
  function consultar<T = unknown>(caminho: string): Promise<T> {
    return responder('GET', new URL(`/api/v1${caminho}`, 'http://teste'), {}).json() as Promise<T>
  }

  return { estado, fetchFalso, enviados, consultar }
}
