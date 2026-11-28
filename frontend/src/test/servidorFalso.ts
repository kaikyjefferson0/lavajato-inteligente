/**
 * Servidor falso em memória para os testes de agendamento, perfil e operação.
 *
 * Diferente de respostas fixas, ele guarda estado e responde como a API real DEPOIS de cada
 * ação: agendar ocupa a vaga (a grade seguinte mostra uma vaga a menos), o check-in muda o status,
 * `avisar_whatsapp` grava o consentimento na conta, o cancelamento libera o pedido. Assim o teste
 * não depende da ordem nem da velocidade das requisições (regra do CONTRIBUTING).
 *
 * Só cobre as regras que as telas mostram; as regras completas são testadas no backend.
 */

import { vi } from 'vitest'
import type { Atendimento, Configuracoes, MotivoDaFila, Servico, StatusAtendimento } from '@/lib/agenda'
import type { Usuario } from '@/lib/auth'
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

type Opcoes = {
  usuario?: Usuario
  atendimentos?: Atendimento[]
  /** Vagas já tomadas por outras pessoas: {"2027-03-11 10:00": 2}. */
  ocupados?: Record<string, number>
  /** Placas com lavagem concluída antes: no check-in viram "Retorno" (cliente antigo). */
  jaVieram?: string[]
  /** Vagas de lavagem (D8); o padrão é o das configurações (2). */
  vagas?: number
}

type Corpo = Record<string, unknown>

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
    vagas: opcoes.vagas ?? CONFIGURACOES.vagas,
    jaVieram: new Set(opcoes.jaVieram ?? []),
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
    if (chave === 'GET /servicos') return respostaJson(200, { itens: SERVICOS })
    if (chave === 'GET /configuracoes') return respostaJson(200, CONFIGURACOES)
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
      if (estado.usuario.papel === 'cliente') {
        const meu = ativoDoCliente()
        const posicao = meu ? ordem.findIndex((o) => o.a.id === meu.id) : -1
        return respostaJson(200, {
          visao: 'cliente',
          meu: meu ? { atendimento_id: meu.id, status: meu.status, posicao: posicao >= 0 ? posicao + 1 : null } : null,
        })
      }
      return respostaJson(200, {
        visao: 'equipe',
        ordem: ordem.map((o, i) => ({ posicao: i + 1, motivo: o.motivo, atendimento: o.a })),
        em_lavagem: estado.atendimentos
          .filter((a) => a.status === 'em_lavagem')
          .sort((x, y) => (x.iniciado_em ?? '').localeCompare(y.iniciado_em ?? '')),
        concluidos: estado.atendimentos
          .filter((a) => a.status === 'concluido')
          .sort((x, y) => (y.concluido_em ?? '').localeCompare(x.concluido_em ?? '')),
        vagas: estado.vagas,
        prioridade_n: PRIORIDADE_N,
      })
    }

    if (chave === 'POST /fila/proximo') {
      const primeiro = ordemDaFila(estado.atendimentos, HOJE)[0]
      if (!primeiro) return erro(409, 'fila_vazia', 'Ninguém está esperando na fila')
      const ocupadas = estado.atendimentos.filter((a) => a.status === 'em_lavagem').length
      if (ocupadas >= estado.vagas) {
        return erro(409, 'vagas_cheias', `Todas as vagas estão ocupadas (${ocupadas} de ${estado.vagas})`)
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

  return { estado, fetchFalso, enviados }
}
