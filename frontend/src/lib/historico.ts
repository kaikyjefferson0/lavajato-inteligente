/**
 * GET /historico/* (só admin, seção 10.4): atendimentos passados com a linha do tempo, mudanças de
 * configuração e avisos do WhatsApp. Listas paginadas no servidor.
 */
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { api } from '@/lib/api'
import {
  hojeEmRecife,
  horaEmRecife,
  MOTIVO_DA_FILA,
  NOME_DO_STATUS,
  ordinal,
  type Atendimento,
  type MotivoDaFila,
  type StatusAtendimento,
  type StatusDoAviso,
  type TipoDeAviso,
} from '@/lib/agenda'
import { formatarDiaMes, type Periodo } from '@/lib/relatorios'

export const POR_PAGINA = 20

export type Pagina<T> = { itens: T[]; total: number; pagina: number; por_pagina: number }

export type Pessoa = { id: number; nome: string }

export type Evento = {
  id: number
  em: string
  tipo: 'criado' | 'status' | 'remarcado'
  status_de: StatusAtendimento | null
  status_para: StatusAtendimento | null
  usuario: Pessoa | null
  detalhe: Record<string, unknown> | null
}

export type Aviso = {
  id: number
  atendimento_id: number
  nome_cliente: string
  placa: string
  tipo: TipoDeAviso
  status: StatusDoAviso
  erro_codigo: string | null
  erro: string | null
  tentativas: number
  criado_em: string
  atualizado_em: string
}

export type AtendimentoComHistorico = Atendimento & { eventos: Evento[]; avisos: Aviso[] }

export type FiltroDeAtendimentos = {
  status: StatusAtendimento[]
  servicoId: number | null
  operadorId: number | null
  busca: string
}

export const FILTRO_VAZIO: FiltroDeAtendimentos = { status: [], servicoId: null, operadorId: null, busca: '' }

/** A query string da lista: período, filtros preenchidos e a página. */
export function parametrosDosAtendimentos(periodo: Periodo, filtro: FiltroDeAtendimentos, pagina: number): string {
  const p = new URLSearchParams({ de: periodo.de, ate: periodo.ate })
  for (const s of filtro.status) p.append('status', s)
  if (filtro.servicoId !== null) p.set('servico_id', String(filtro.servicoId))
  if (filtro.operadorId !== null) p.set('operador_id', String(filtro.operadorId))
  const busca = filtro.busca.trim()
  if (busca) p.set('busca', busca)
  p.set('pagina', String(pagina))
  p.set('por_pagina', String(POR_PAGINA))
  return p.toString()
}

export function useHistoricoDeAtendimentos(periodo: Periodo | null, filtro: FiltroDeAtendimentos, pagina: number) {
  const consulta = periodo ? parametrosDosAtendimentos(periodo, filtro, pagina) : ''
  return useQuery({
    queryKey: ['historico', 'atendimentos', consulta],
    queryFn: () => api.get<Pagina<Atendimento>>(`/historico/atendimentos?${consulta}`),
    enabled: periodo !== null,
    // Trocar filtro ou página mantém a lista anterior esmaecida até chegar a nova (sem piscar).
    placeholderData: keepPreviousData,
  })
}

export function useAtendimentoComHistorico(id: number | null) {
  return useQuery({
    queryKey: ['historico', 'atendimento', id],
    queryFn: () => api.get<AtendimentoComHistorico>(`/historico/atendimentos/${id}`),
    enabled: id !== null,
  })
}

/** "Página 2 de 5": quantas páginas a lista tem (pelo menos 1). */
export function totalDePaginas(total: number, porPagina = POR_PAGINA): number {
  return Math.max(1, Math.ceil(total / porPagina))
}

// --- Linha do tempo ---------------------------------------------------------------------------

/** "10/03 às 08:30" (Recife). */
export function diaEHora(instante: string): string {
  return `${formatarDiaMes(hojeEmRecife(new Date(instante)))} às ${horaEmRecife(instante)}`
}

const PASSOS: Record<string, { texto: string; desfeito?: boolean }> = {
  'agendado>aguardando': { texto: 'Registrou a chegada' },
  'aguardando>agendado': { texto: 'Desfez a chegada', desfeito: true },
  'aguardando>em_lavagem': { texto: 'Iniciou a lavagem' },
  'em_lavagem>aguardando': { texto: 'Desfez o início da lavagem', desfeito: true },
  'em_lavagem>concluido': { texto: 'Concluiu a lavagem' },
  'concluido>em_lavagem': { texto: 'Desfez a conclusão', desfeito: true },
  'concluido>entregue': { texto: 'Entregou o carro' },
  'entregue>concluido': { texto: 'Desfez a entrega', desfeito: true },
}

export type Passo = { texto: string; desfeito: boolean; detalhe: string | null }

/** O evento em linguagem simples: o que aconteceu, se foi um desfazer e um detalhe opcional. */
export function descreverEvento(evento: Evento): Passo {
  const d = evento.detalhe ?? {}
  if (evento.tipo === 'criado') {
    return {
      texto: evento.status_para === 'agendado' ? 'Agendou pelo app' : 'Cadastrou no balcão',
      desfeito: false,
      detalhe: null,
    }
  }
  if (evento.tipo === 'remarcado') {
    const para = typeof d.para === 'string' ? d.para : ''
    const [dia = '', hora = ''] = para.split(' ')
    return { texto: 'Remarcou', desfeito: false, detalhe: dia ? `Para ${formatarDiaMes(dia)} às ${hora}` : null }
  }
  const de = evento.status_de ?? ''
  const para = evento.status_para ?? ''
  if (para === 'cancelado') return { texto: 'Cancelou', desfeito: false, detalhe: null }
  if (para === 'nao_compareceu') {
    return {
      texto: evento.usuario ? 'Marcou que não compareceu' : 'Não compareceu',
      desfeito: false,
      detalhe: evento.usuario ? null : 'Marcado automaticamente depois da tolerância',
    }
  }
  const passo = PASSOS[`${de}>${para}`]
  let detalhe: string | null = null
  if (para === 'em_lavagem' && typeof d.posicao === 'number' && typeof d.motivo === 'string') {
    const motivo = MOTIVO_DA_FILA[d.motivo as MotivoDaFila]
    detalhe = `Posição na fila: ${ordinal(d.posicao)}${motivo ? ` · ${motivo}` : ''}`
  }
  return {
    texto: passo?.texto ?? `${NOME_DO_STATUS[de as StatusAtendimento] ?? de} → ${NOME_DO_STATUS[para as StatusAtendimento] ?? para}`,
    desfeito: passo?.desfeito ?? false,
    detalhe,
  }
}

/** O aviso pelo nome que o operador conhece. */
export const NOME_DO_AVISO: Record<TipoDeAviso, string> = {
  iniciou: 'Lavagem iniciada',
  concluiu: 'Carro pronto',
  entrega: 'Entrega',
}

/** Status do aviso em texto (o ícone e a cor só reforçam). */
export const TEXTO_DO_STATUS_DO_AVISO: Record<StatusDoAviso, string> = {
  pendente: 'Enviando',
  registrada: 'Modo teste (envio manual)',
  enviada: 'Enviado',
  entregue: 'Entregue',
  lida: 'Lido',
  falhou: 'Falhou',
  ignorada: 'Não enviado',
}

// --- Mudanças de configuração e avisos -------------------------------------------------------

export type MudancaDeConfiguracao = {
  /** "c12" (configuração) ou "s3" (tempo de um tipo de lavagem): único entre as duas origens. */
  id: string
  origem: 'configuracao' | 'servico'
  /** A chave da configuração ou o campo do tipo (`duracao_min`). */
  chave: string
  servico_id: number | null
  servico_nome: string | null
  valor_anterior: string | null
  valor_novo: string | null
  em: string
  usuario: Pessoa | null
  motivo: string | null
}

export type FiltroDeAvisos = { status: StatusDoAviso | null; tipo: TipoDeAviso | null }

function paginaDoPeriodo(periodo: Periodo, pagina: number): URLSearchParams {
  return new URLSearchParams({ de: periodo.de, ate: periodo.ate, pagina: String(pagina), por_pagina: String(POR_PAGINA) })
}

export function useMudancasDeConfiguracao(periodo: Periodo | null, pagina: number) {
  const consulta = periodo ? paginaDoPeriodo(periodo, pagina).toString() : ''
  return useQuery({
    queryKey: ['historico', 'configuracoes', consulta],
    queryFn: () => api.get<Pagina<MudancaDeConfiguracao>>(`/historico/configuracoes?${consulta}`),
    enabled: periodo !== null,
    placeholderData: keepPreviousData,
  })
}

export function useAvisos(periodo: Periodo | null, filtro: FiltroDeAvisos, pagina: number) {
  let consulta = ''
  if (periodo) {
    const p = paginaDoPeriodo(periodo, pagina)
    if (filtro.status) p.set('status', filtro.status)
    if (filtro.tipo) p.set('tipo', filtro.tipo)
    consulta = p.toString()
  }
  return useQuery({
    queryKey: ['historico', 'notificacoes', consulta],
    queryFn: () => api.get<Pagina<Aviso>>(`/historico/notificacoes?${consulta}`),
    enabled: periodo !== null,
    placeholderData: keepPreviousData,
  })
}

const NOMES_DAS_CONFIGURACOES: Record<string, string> = {
  vagas: 'Vagas de lavagem',
  prioridade_n: 'Prioridade da fila',
  previsao_ativa: 'Tempo previsto',
  tolerancia_min: 'Tolerância de atraso',
  abertura: 'Abertura',
  fechamento: 'Fechamento',
  intervalo_min: 'Intervalo entre horários',
  dias_semana: 'Dias de funcionamento',
  antecedencia_min: 'Antecedência mínima',
  horizonte_dias: 'Agenda aberta até',
  whatsapp_avisos: 'Avisos pelo WhatsApp',
  pix_chave: 'Chave PIX',
  pix_tipo: 'Tipo da chave PIX',
  pix_nome: 'Nome de quem recebe o PIX',
}

/** O que mudou, como aparece na tela: "Vagas de lavagem", "Tempo da Lavagem completa". */
export function nomeDaMudanca(m: MudancaDeConfiguracao): string {
  if (m.origem === 'servico') return m.chave === 'duracao_min' ? `Tempo da ${m.servico_nome ?? 'lavagem'}` : `${m.servico_nome}: ${m.chave}`
  return NOMES_DAS_CONFIGURACOES[m.chave] ?? m.chave
}

const DIAS = ['', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb', 'dom']
const TIPOS_PIX: Record<string, string> = { celular: 'Celular', email: 'E-mail', cpf_cnpj: 'CPF ou CNPJ', aleatoria: 'Aleatória' }

/** O valor guardado (texto) em linguagem simples; vazio vira "—". */
export function valorDaMudanca(m: MudancaDeConfiguracao, valor: string | null): string {
  if (valor === null || valor === '') return '—'
  const chave = m.origem === 'servico' ? `servico.${m.chave}` : m.chave
  switch (chave) {
    case 'servico.duracao_min':
    case 'tolerancia_min':
    case 'intervalo_min':
    case 'antecedencia_min':
      return `${valor} min`
    case 'horizonte_dias':
      return `${valor} dias`
    case 'previsao_ativa':
      return valor === '1' ? 'Ligado' : 'Desligado'
    case 'prioridade_n':
      return `${valor} novos para cada antigo`
    case 'dias_semana':
      return valor
        .split(',')
        .map((d) => DIAS[Number(d)] ?? d)
        .join(', ')
    case 'whatsapp_avisos':
      return valor
        .split(',')
        .map((t) => NOME_DO_AVISO[t as TipoDeAviso] ?? t)
        .join(', ')
    case 'pix_tipo':
      return TIPOS_PIX[valor] ?? valor
    default:
      return valor
  }
}
