/**
 * GET /relatorios (só admin, seção 10.3): finanças e tempos de um período de até 31 dias.
 * Valores em centavos e tempos em minutos; a formatação em R$ e as datas ficam aqui.
 */
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '@/lib/api'
import { formatarPreco, hojeEmRecife, somarDias, type FormaPagamento } from '@/lib/agenda'

export type Tempo = { media: number | null; mediana: number | null }

export type Relatorio = {
  de: string
  ate: string
  totais: { faturamento_centavos: number; atendimentos: number; ticket_medio_centavos: number }
  /** Todos os dias do período, inclusive os sem atendimento. */
  por_dia: { data: string; faturamento_centavos: number; atendimentos: number }[]
  por_tipo: { servico_id: number; nome: string; atendimentos: number; faturamento_centavos: number }[]
  /** Sempre as 4 formas, na ordem pix, dinheiro, débito, crédito. */
  por_forma: { forma: FormaPagamento; atendimentos: number; faturamento_centavos: number }[]
  tempos_min: { espera: Tempo; lavagem: Tempo; permanencia: Tempo }
  por_operador: { usuario_id: number; nome: string; iniciados: number; concluidos: number }[]
}

export type Periodo = { de: string; ate: string }

export type Atalho = 'hoje' | '7' | '30' | 'personalizado'

export const MAXIMO_DE_DIAS = 31

/** O período de um atalho, terminando hoje (dia de Recife). */
export function periodoDoAtalho(atalho: Exclude<Atalho, 'personalizado'>, hoje: string): Periodo {
  if (atalho === 'hoje') return { de: hoje, ate: hoje }
  return { de: somarDias(hoje, -(Number(atalho) - 1)), ate: hoje }
}

/** Quantos dias tem o período, contando o primeiro e o último. */
export function diasNoPeriodo({ de, ate }: Periodo): number {
  return Math.round((Date.parse(`${ate}T12:00:00Z`) - Date.parse(`${de}T12:00:00Z`)) / 86_400_000) + 1
}

/** As mesmas regras da API: datas preenchidas, início antes do fim, no máximo 31 dias. */
export function validarPeriodo(periodo: Periodo): string | null {
  if (!periodo.de || !periodo.ate) return 'Escolha as duas datas.'
  if (periodo.de > periodo.ate) return 'A data final precisa ser igual ou depois da inicial.'
  if (diasNoPeriodo(periodo) > MAXIMO_DE_DIAS) return `Escolha um período de até ${MAXIMO_DE_DIAS} dias.`
  return null
}

export function useRelatorio(periodo: Periodo | null) {
  return useQuery({
    queryKey: ['relatorios', periodo?.de, periodo?.ate],
    queryFn: () => api.get<Relatorio>(`/relatorios?de=${periodo!.de}&ate=${periodo!.ate}`),
    enabled: periodo !== null,
    // Trocar de período mantém os números anteriores na tela até chegarem os novos (sem piscar).
    placeholderData: keepPreviousData,
  })
}

export const formatarReais = formatarPreco

const formatoData = new Intl.DateTimeFormat('pt-BR', { day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'UTC' })
const formatoDiaMes = new Intl.DateTimeFormat('pt-BR', { day: '2-digit', month: '2-digit', timeZone: 'UTC' })
const formatoExtenso = new Intl.DateTimeFormat('pt-BR', { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'UTC' })

/** "AAAA-MM-DD" → "10/03/2027" (o dia vira meio-dia UTC: não muda com o fuso de quem olha). */
export function formatarData(dia: string): string {
  return formatoData.format(new Date(`${dia}T12:00:00Z`))
}

/** "AAAA-MM-DD" → "10/03". */
export function formatarDiaMes(dia: string): string {
  return formatoDiaMes.format(new Date(`${dia}T12:00:00Z`))
}

/** "AAAA-MM-DD" → "quarta-feira, 10 de março". */
export function formatarDiaPorExtenso(dia: string): string {
  return formatoExtenso.format(new Date(`${dia}T12:00:00Z`))
}

/** "10/03/2027" ou "04/03/2027 a 10/03/2027". */
export function descreverPeriodo({ de, ate }: Periodo): string {
  return de === ate ? formatarData(de) : `${formatarData(de)} a ${formatarData(ate)}`
}

/** Minutos para leitura: "—" sem dado, "45 min", "1 h 05 min". */
export function formatarMinutos(min: number | null): string {
  if (min === null) return '—'
  if (min < 60) return `${min} min`
  const horas = Math.floor(min / 60)
  const resto = min % 60
  return resto ? `${horas} h ${String(resto).padStart(2, '0')} min` : `${horas} h`
}

/** Parte de um total em porcentagem inteira ("0%" sem total). */
export function porcentagem(parte: number, total: number): string {
  return `${total ? Math.round((parte / total) * 100) : 0}%`
}

/** O período escolhido no seletor (Finanças e Histórico): atalho ou datas, validado como na API. */
export type EscolhaDePeriodo = {
  hoje: string
  atalho: Atalho
  personalizado: Periodo
  aoMudarAtalho: (atalho: Atalho) => void
  aoMudarPersonalizado: (periodo: Periodo) => void
  erro: string | null
  /** null enquanto o personalizado está inválido: não há o que pedir à API. */
  periodo: Periodo | null
}

export function usePeriodo(inicial: Exclude<Atalho, 'personalizado'> = 'hoje'): EscolhaDePeriodo {
  const hoje = hojeEmRecife()
  const [atalho, setAtalho] = useState<Atalho>(inicial)
  const [personalizado, setPersonalizado] = useState<Periodo>(() => periodoDoAtalho('7', hoje))
  const erro = atalho === 'personalizado' ? validarPeriodo(personalizado) : null
  const periodo = atalho === 'personalizado' ? (erro ? null : personalizado) : periodoDoAtalho(atalho, hoje)
  return {
    hoje,
    atalho,
    personalizado,
    aoMudarAtalho: setAtalho,
    aoMudarPersonalizado: setPersonalizado,
    erro,
    periodo,
  }
}
