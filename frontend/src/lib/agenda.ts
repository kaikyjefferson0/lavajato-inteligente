/**
 * Agendamento e operação do dia: tipos da API, consultas (TanStack Query), datas no fuso de
 * Recife e as mensagens simples dos erros 409/422.
 *
 * Datas da API: `data_agendada` "AAAA-MM-DD" e `horario_agendado` "HH:MM" já em Recife;
 * os instantes (`chegada_em`, `agendado_para`) em ISO UTC, formatados aqui para Recife.
 */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { usePlanoB } from './tempo-real'
import { api, ErroApi } from './api'

export const FUSO = 'America/Recife'

export type Servico = {
  id: number
  nome: string
  descricao: string
  preco_centavos: number
  duracao_min: number | null
  ativo: boolean
  ordem: number
}

export type Configuracoes = {
  vagas: number
  tolerancia_min: number
  previsao_ativa: boolean
  abertura: string
  fechamento: string
  intervalo_min: number
  dias_semana: number[]
  antecedencia_min: number
  horizonte_dias: number
  /** Operador e admin: o N da fila (seção 7), a cada N clientes novos, 1 que já veio. */
  prioridade_n?: number
  /** Só para o admin: o que falta para ligar o tempo previsto (seção 8). */
  pendencias_previsao?: Pendencia[]
  /** Só para o admin: o PIX das mensagens (seção 13). Vazios = sem PIX. */
  pix_chave?: string
  pix_tipo?: string
  pix_nome?: string
  /** Só para o admin: o texto da mensagem de início (config/mensagens-bot.json), para a prévia. */
  modelo_iniciou?: string
  /** Só para o admin: os avisos por WhatsApp ligados (seção 12). */
  whatsapp_avisos?: TipoDeAviso[]
  /** Só para o admin: envio real (Cloud API) ou modo teste (console, envio pelo wa.me). */
  whatsapp_modo?: ModoDoWhatsApp
}

/** Os avisos por WhatsApp que o admin liga e desliga. */
export type TipoDeAviso = 'iniciou' | 'concluiu' | 'entrega'
export type ModoDoWhatsApp = 'cloud_api' | 'console'

/** Status da última mensagem de WhatsApp do atendimento (`registrada` = modo teste, só no log). */
export type StatusDoAviso = 'pendente' | 'registrada' | 'enviada' | 'entregue' | 'lida' | 'falhou' | 'ignorada'

/** O último aviso por WhatsApp de um carro lavando ou pronto (seção 12). */
export type AvisoWhatsApp = {
  tipo: TipoDeAviso | null
  /** null: o admin desligou esse aviso (não há linha). */
  status: StatusDoAviso | null
  /** O motivo em linguagem simples (falhou ou ignorada). */
  erro: string | null
  /** O código: sem_consentimento, sem_celular, 131031... */
  motivo: string | null
  /** A última mensagem de andamento, com o link de acompanhamento: o texto do wa.me. */
  texto: string | null
}

/** Uma pendência do tempo previsto: `campo` é "vagas" ou "servicos.{id}.duracao_min". */
export type Pendencia = { campo: string; mensagem: string }

export type HorarioDisponivel = { horario: string; vagas_livres: number }

export type GradeDoDia = {
  data: string
  capacidade: number
  horarios: HorarioDisponivel[]
  motivo: { codigo: string; mensagem: string } | null
}

export type StatusAtendimento =
  | 'agendado'
  | 'aguardando'
  | 'em_lavagem'
  | 'concluido'
  | 'entregue'
  | 'cancelado'
  | 'nao_compareceu'

export type Atendimento = {
  id: number
  origem: 'app' | 'balcao'
  nome_cliente: string
  celular: string | null
  whatsapp_consentimento: boolean
  placa: string
  modelo: string
  servico_id: number
  servico_nome: string
  preco_centavos: number | null
  duracao_min: number | null
  data_agendada: string
  horario_agendado: string | null
  agendado_para: string | null
  status: StatusAtendimento
  cliente_novo: boolean | null
  chegada_em: string | null
  iniciado_em: string | null
  concluido_em: string | null
  cancelado_em: string | null
  nao_compareceu_em: string | null
  entregue_em: string | null
  forma_pagamento: FormaPagamento | null
  criado_em: string
}

export type FormaPagamento = 'pix' | 'dinheiro' | 'debito' | 'credito'

/** Na ordem dos botões do Dialog de entrega. */
export const FORMAS_DE_PAGAMENTO: { valor: FormaPagamento; nome: string }[] = [
  { valor: 'pix', nome: 'PIX' },
  { valor: 'dinheiro', nome: 'Dinheiro' },
  { valor: 'debito', nome: 'Débito' },
  { valor: 'credito', nome: 'Crédito' },
]

/** Um pronto da lista do operador: traz o valor a cobrar (D16: só na entrega). */
export type ProntoParaEntrega = Atendimento & { valor_a_cobrar_centavos: number; whatsapp?: AvisoWhatsApp | null }

/** Um carro lavando: a previsão e o último aviso por WhatsApp. */
export type CarroLavando = Atendimento & Previsto & { whatsapp?: AvisoWhatsApp | null }

/** Resposta do PATCH /status: na entrega do balcão, o agradecimento pronto para copiar. */
export type AtendimentoMudado = Atendimento & { mensagem_entrega?: string | null }

export type DadosAgendamento = {
  servico_id: number
  data: string
  horario: string
  placa: string
  modelo: string
  avisar_whatsapp: boolean
}

export type DadosBalcao = {
  nome: string
  placa: string
  modelo: string
  servico_id: number
  celular?: string
  consentimento_whatsapp: boolean
}

type Lista<T> = { itens: T[] }

/** Por que o cliente está nesta posição (seção 7). */
export type MotivoDaFila = 'primeira_visita' | 'vez_dos_antigos' | 'ordem_de_chegada'

/** Tempo previsto (seção 8): nulos com a previsão desligada. `previsto` em ISO UTC, já arredondado. */
export type Previsto = { previsto: string | null; atrasado: boolean | null }

export type ItemDaOrdem = { posicao: number; motivo: MotivoDaFila; atendimento: Atendimento } & Previsto

/** GET /fila para operador e admin. */
export type FilaDaEquipe = {
  visao: 'equipe'
  ordem: ItemDaOrdem[]
  em_lavagem: CarroLavando[]
  /** Todo pronto ainda não entregue, de qualquer dia, o mais recente primeiro. */
  concluidos: ProntoParaEntrega[]
  vagas: number
  prioridade_n: number
  previsao_ativa: boolean
  /** "console" (modo teste): o operador manda os avisos pelo wa.me. */
  whatsapp_modo?: ModoDoWhatsApp
}

/** GET /fila para o cliente: só o próprio pedido ativo, sem dado de outra pessoa. */
export type FilaDoCliente = {
  visao: 'cliente'
  meu:
    | ({
        atendimento_id: number
        status: StatusAtendimento
        posicao: number | null
        minutos_restantes: number | null
      } & Previsto)
    | null
  previsao_ativa: boolean
}

/** O motivo em linguagem simples, como aparece para o operador. */
export const MOTIVO_DA_FILA: Record<MotivoDaFila, string> = {
  primeira_visita: 'Prioridade: primeira visita',
  vez_dos_antigos: 'Vez dos clientes que já vieram',
  ordem_de_chegada: 'Ordem de chegada',
}

/**
 * Com o tempo real no ar (seção 11), as telas não buscam de novo sozinhas: o SSE atualiza o cache.
 * Fora do ar, voltam a buscar a cada 30 s (`usePlanoB`). O TanStack Query só faz isso com a aba
 * visível (`refetchIntervalInBackground` fica false) e busca na hora quando a aba volta.
 */

/** Ativos = ocupam a conta e a placa (P2). */
export const STATUS_ATIVOS: readonly StatusAtendimento[] = [
  'agendado',
  'aguardando',
  'em_lavagem',
  'concluido',
]

/** Status em linguagem simples, como o cliente e o operador falam. */
export const NOME_DO_STATUS: Record<StatusAtendimento, string> = {
  agendado: 'Agendado',
  aguardando: 'Na fila',
  em_lavagem: 'Lavando',
  concluido: 'Pronto',
  entregue: 'Entregue',
  cancelado: 'Cancelado',
  nao_compareceu: 'Não compareceu',
}

// --- Consultas ------------------------------------------------------------------------------

export const CHAVES = {
  servicos: ['servicos'] as const,
  configuracoes: ['configuracoes'] as const,
  horarios: (data: string) => ['horarios', data] as const,
  meus: ['atendimentos', 'meus'] as const,
  doDia: (data: string) => ['atendimentos', 'dia', data] as const,
  fila: ['fila'] as const,
}

export function useServicos() {
  return useQuery({
    queryKey: CHAVES.servicos,
    queryFn: async () => (await api.get<Lista<Servico>>('/servicos')).itens,
    staleTime: 5 * 60_000,
  })
}

export function useConfiguracoes() {
  return useQuery({
    queryKey: CHAVES.configuracoes,
    queryFn: () => api.get<Configuracoes>('/configuracoes'),
    staleTime: 5 * 60_000,
  })
}

export function useGrade(data: string | null) {
  return useQuery({
    queryKey: CHAVES.horarios(data ?? ''),
    queryFn: () => api.get<GradeDoDia>(`/horarios-disponiveis?data=${data}`),
    enabled: data !== null,
    // As vagas mudam a cada agendamento de outra pessoa: sempre busca de novo ao voltar.
    staleTime: 0,
  })
}

/**
 * Atendimentos do cliente logado, o mais recente primeiro (a API recorta pela sessão).
 * Com um pedido ativo, o SSE pede de novo quando o status muda; fora do ar, plano B de 30 s.
 */
export function useMeusAtendimentos() {
  const planoB = usePlanoB()
  return useQuery({
    queryKey: CHAVES.meus,
    queryFn: async () => (await api.get<Lista<Atendimento>>('/atendimentos')).itens,
    refetchInterval: (query) =>
      query.state.data?.some((a) => STATUS_ATIVOS.includes(a.status)) ? planoB : false,
  })
}

/** Agenda do dia para o operador: o SSE pede de novo a cada mudança; fora do ar, a cada 30 s. */
export function useAtendimentosDoDia(data: string) {
  const planoB = usePlanoB()
  return useQuery({
    queryKey: CHAVES.doDia(data),
    queryFn: async () =>
      (await api.get<Lista<Atendimento>>(`/atendimentos?data=${data}`)).itens,
    refetchInterval: planoB,
  })
}

/** A fila na ordem calculada, os carros em lavagem e os prontos do dia (operador e admin). */
export function useFilaDaEquipe() {
  const planoB = usePlanoB()
  return useQuery({
    queryKey: CHAVES.fila,
    queryFn: () => api.get<FilaDaEquipe>('/fila'),
    refetchInterval: planoB,
  })
}

/** A posição do próprio pedido na fila (cliente). */
export function useMinhaPosicao(ativo: boolean) {
  const planoB = usePlanoB()
  return useQuery({
    queryKey: CHAVES.fila,
    queryFn: () => api.get<FilaDoCliente>('/fila'),
    enabled: ativo,
    refetchInterval: planoB,
  })
}

function useAoMudarAtendimentos() {
  const queryClient = useQueryClient()
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: ['atendimentos'] }),
      queryClient.invalidateQueries({ queryKey: ['horarios'] }),
      queryClient.invalidateQueries({ queryKey: CHAVES.fila }),
    ])
}

/**
 * "Iniciar lavagem": a API escolhe o carro pela ordem da fila (D9), mas só se o primeiro ainda for
 * o que o operador viu (`atendimento_id_esperado`); senão 409 `status_mudou` e nada é iniciado.
 */
export function useIniciarProximo() {
  const atualizar = useAoMudarAtendimentos()
  return useMutation({
    mutationFn: (esperado: number) =>
      api.post<Atendimento>('/fila/proximo', { atendimento_id_esperado: esperado }),
    // Também no erro: vagas_cheias e fila_vazia dizem que a tela estava velha.
    onSettled: atualizar,
  })
}

/** Erros que dizem que a grade da tela ficou velha: atualiza os horários para a pessoa escolher outro. */
const ERROS_DE_HORARIO = new Set(['horario_lotado', 'fora_da_janela', 'fora_do_funcionamento'])

export function ehErroDeHorario(erro: unknown): boolean {
  return erro instanceof ErroApi && ERROS_DE_HORARIO.has(erro.codigo)
}

export function useAgendar() {
  const atualizar = useAoMudarAtendimentos()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (dados: DadosAgendamento) => api.post<Atendimento>('/atendimentos', dados),
    onSuccess: async () => {
      // avisar_whatsapp pode ter gravado o consentimento na conta.
      await Promise.all([atualizar(), queryClient.invalidateQueries({ queryKey: ['usuarios', 'eu'] })])
    },
    onError: (erro) => {
      if (ehErroDeHorario(erro)) void queryClient.invalidateQueries({ queryKey: ['horarios'] })
    },
  })
}

export function useRemarcar() {
  const atualizar = useAoMudarAtendimentos()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, data, horario }: { id: number; data: string; horario: string }) =>
      api.patch<Atendimento>(`/atendimentos/${id}`, { data, horario }),
    onSuccess: atualizar,
    onError: (erro) => {
      if (ehErroDeHorario(erro)) void queryClient.invalidateQueries({ queryKey: ['horarios'] })
    },
  })
}

export function useMudarStatus() {
  const atualizar = useAoMudarAtendimentos()
  return useMutation({
    mutationFn: ({
      id,
      status,
      statusAtual,
    }: {
      id: number
      status: StatusAtendimento
      statusAtual: StatusAtendimento
    }) =>
      api.patch<Atendimento>(`/atendimentos/${id}/status`, { status, status_atual: statusAtual }),
    // Também no erro: um 409 status_mudou quer dizer que a tela estava velha.
    onSettled: atualizar,
  })
}

/** "Entregar": concluido → entregue com a forma de pagamento (obrigatória na API: 422). */
export function useEntregar() {
  const atualizar = useAoMudarAtendimentos()
  return useMutation({
    mutationFn: ({ id, forma }: { id: number; forma: FormaPagamento }) =>
      api.patch<AtendimentoMudado>(`/atendimentos/${id}/status`, {
        status: 'entregue',
        status_atual: 'concluido',
        forma_pagamento: forma,
      }),
    onSettled: atualizar,
  })
}

export function useCadastrarBalcao() {
  const atualizar = useAoMudarAtendimentos()
  return useMutation({
    mutationFn: (dados: DadosBalcao) => api.post<Atendimento>('/atendimentos', dados),
    onSuccess: atualizar,
  })
}

// --- Erros em linguagem simples ------------------------------------------------------------

const MENSAGENS: Record<string, string> = {
  horario_lotado: 'Esse horário acabou de lotar, escolha outro.',
  fora_da_janela: 'Esse horário não está mais disponível. Escolha outro.',
  fora_do_funcionamento: 'O lava-jato não atende nesse dia ou horário. Escolha outro.',
  pedido_ativo: 'Você já tem uma lavagem marcada. Remarque ou cancele a atual.',
  placa_ativa: 'Essa placa já tem uma lavagem marcada ou em andamento.',
  // A ação chega depois da de outra pessoa: a tela já foi atualizada antes do aviso aparecer.
  status_mudou: 'Outra pessoa já mexeu neste atendimento. A tela já mostra como ficou.',
  fora_do_dia: 'Isso só pode ser feito no dia agendado.',
  fila_vazia: 'Ninguém está esperando na fila. A lista foi atualizada.',
  pagamento_obrigatorio: 'Escolha a forma de pagamento antes de confirmar.',
  sem_conexao: 'Sem conexão com o servidor. Confira a internet e tente de novo.',
}

export function mensagemAmigavel(erro: unknown): string {
  if (erro instanceof ErroApi) return MENSAGENS[erro.codigo] ?? erro.message
  return 'Algo deu errado. Tente de novo.'
}

// --- Datas em Recife -----------------------------------------------------------------------

const formatoDia = new Intl.DateTimeFormat('en-CA', {
  timeZone: FUSO,
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
})
const formatoHora = new Intl.DateTimeFormat('pt-BR', {
  timeZone: FUSO,
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
})
// Os dias "AAAA-MM-DD" viram meio-dia UTC: o dia da semana não muda com o fuso de quem olha.
const formatoSemanaCurta = new Intl.DateTimeFormat('pt-BR', { weekday: 'short', timeZone: 'UTC' })
const formatoSemanaLonga = new Intl.DateTimeFormat('pt-BR', { weekday: 'long', timeZone: 'UTC' })
const formatoDiaMes = new Intl.DateTimeFormat('pt-BR', {
  day: '2-digit',
  month: '2-digit',
  timeZone: 'UTC',
})
const formatoPreco = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' })

/** "AAAA-MM-DD" de hoje em Recife. */
export function hojeEmRecife(agora: Date = new Date()): string {
  return formatoDia.format(agora)
}

/** "HH:MM" de um instante, em Recife. */
export function horaEmRecife(instante: Date | string): string {
  return formatoHora.format(typeof instante === 'string' ? new Date(instante) : instante)
}

function meioDia(dia: string): Date {
  return new Date(`${dia}T12:00:00Z`)
}

export function somarDias(dia: string, dias: number): string {
  const data = meioDia(dia)
  data.setUTCDate(data.getUTCDate() + dias)
  return data.toISOString().slice(0, 10)
}

/** 1 = segunda ... 7 = domingo (ISO, como `dias_semana`). */
export function diaDaSemana(dia: string): number {
  return meioDia(dia).getUTCDay() || 7
}

function semPonto(texto: string): string {
  return texto.replace('.', '')
}

/** "Hoje", "Amanhã" ou "sex 28/11". */
export function rotuloDoDia(dia: string, hoje: string): string {
  if (dia === hoje) return 'Hoje'
  if (dia === somarDias(hoje, 1)) return 'Amanhã'
  const data = meioDia(dia)
  return `${semPonto(formatoSemanaCurta.format(data))} ${formatoDiaMes.format(data)}`
}

/** "sexta-feira, 28/11" (ou "hoje, 28/11" e "amanhã, 28/11" quando `hoje` é informado). */
export function diaPorExtenso(dia: string, hoje?: string): string {
  const data = meioDia(dia)
  const nome =
    hoje && dia === hoje
      ? 'hoje'
      : hoje && dia === somarDias(hoje, 1)
        ? 'amanhã'
        : formatoSemanaLonga.format(data)
  return `${nome}, ${formatoDiaMes.format(data)}`
}

function minutos(horario: string): number {
  const [h = 0, m = 0] = horario.split(':').map(Number)
  return h * 60 + m
}

/** Ainda há horário hoje que respeite a antecedência? (a mesma conta da API, para esconder "Hoje"). */
export function aindaHaHorarioHoje(config: Configuracoes, agora: Date): boolean {
  const abertura = minutos(config.abertura)
  const fechamento = minutos(config.fechamento)
  if (fechamento <= abertura) return false
  const ultimo =
    abertura + Math.floor((fechamento - abertura - 1) / config.intervalo_min) * config.intervalo_min
  return ultimo >= minutos(horaEmRecife(agora)) + config.antecedencia_min
}

/** Próximos dias em que o lava-jato abre, dentro do horizonte, começando por hoje. */
export function proximosDiasAbertos(config: Configuracoes, agora: Date, quantos = 7): string[] {
  const hoje = hojeEmRecife(agora)
  const dias: string[] = []
  for (let i = 0; i <= config.horizonte_dias && dias.length < quantos; i++) {
    const dia = somarDias(hoje, i)
    if (!config.dias_semana.includes(diaDaSemana(dia))) continue
    if (i === 0 && !aindaHaHorarioHoje(config, agora)) continue
    dias.push(dia)
  }
  return dias
}

/** "3º" (posição na fila). */
export function ordinal(n: number): string {
  return `${n}º`
}

/** Minutos inteiros entre um instante ISO e agora ("há quanto tempo está lavando"). */
export function minutosDesde(instante: string, agora: Date = new Date()): number {
  return Math.max(0, Math.floor((agora.getTime() - new Date(instante).getTime()) / 60_000))
}

/** "agora há pouco", "há 1 min", "há 1 h 05 min". */
export function haQuantoTempo(minutos: number): string {
  if (minutos < 1) return 'agora há pouco'
  if (minutos < 60) return `há ${minutos} min`
  const resto = minutos % 60
  return `há ${Math.floor(minutos / 60)} h${resto ? ` ${String(resto).padStart(2, '0')} min` : ''}`
}

/**
 * Selo do pronto antigo: "Pronto desde ontem" ou "Pronto desde 28/11". Null quando ficou pronto
 * hoje (no fuso de Recife): só o carro esquecido de outro dia ganha o selo.
 */
export function prontoDesde(concluidoEm: string, agora: Date = new Date()): string | null {
  const hoje = hojeEmRecife(agora)
  const dia = hojeEmRecife(new Date(concluidoEm))
  if (dia >= hoje) return null
  if (dia === somarDias(hoje, -1)) return 'Pronto desde ontem'
  return `Pronto desde ${formatoDiaMes.format(meioDia(dia))}`
}

/** Placa só com letras e números, em maiúsculas: a mesma normalização da busca da API. */
export function trechoDePlaca(texto: string): string {
  return texto.toUpperCase().replace(/[^A-Z0-9]/g, '')
}

export function formatarPreco(centavos: number): string {
  // O Intl separa "R$" do valor com espaço sem quebra; normaliza para espaço comum.
  return formatoPreco.format(centavos / 100).replace(/\s/u, ' ')
}

export function formatarDuracao(min: number | null): string | null {
  if (!min) return null
  const horas = Math.floor(min / 60)
  const resto = min % 60
  if (!horas) return `${resto} min`
  return resto ? `${horas} h ${resto} min` : `${horas} h`
}

export function vagasLivres(n: number): string {
  if (n <= 0) return 'Lotado'
  return n === 1 ? '1 vaga' : `${n} vagas`
}

/**
 * "cerca de 25 min", "cerca de 1 h", "cerca de 1 h 20 min": a estimativa não promete exatidão, então
 * os minutos também vão em blocos de 5 (o horário já vem arredondado para cima em 5 min).
 */
export function cercaDe(total: number): string {
  const minutos = Math.max(5, Math.round(total / 5) * 5)
  if (minutos < 60) return `cerca de ${minutos} min`
  const horas = Math.floor(minutos / 60)
  const resto = minutos % 60
  return `cerca de ${horas} h${resto ? ` ${resto} min` : ''}`
}

/** O "agora" que muda a cada minuto (para "lavando há 12 min"). */
export function useAgoraPorMinuto() {
  const [agora, setAgora] = useState(() => new Date())
  useEffect(() => {
    const relogio = setInterval(() => setAgora(new Date()), 60_000)
    return () => clearInterval(relogio)
  }, [])
  return agora
}
