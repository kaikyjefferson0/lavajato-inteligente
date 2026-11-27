import { describe, expect, it } from 'vitest'
import {
  aindaHaHorarioHoje,
  diaDaSemana,
  diaPorExtenso,
  formatarDuracao,
  formatarPreco,
  hojeEmRecife,
  horaEmRecife,
  mensagemAmigavel,
  proximosDiasAbertos,
  rotuloDoDia,
  vagasLivres,
  type Configuracoes,
} from './agenda'
import { ErroApi } from './api'

const CONFIG: Configuracoes = {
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

// Horários fixos (nunca o relógio real): quarta, 10/03/2027, em Recife (UTC-3).
const QUARTA_9H = new Date('2027-03-10T12:00:00Z')
const QUARTA_17H10 = new Date('2027-03-10T20:10:00Z')
const TERCA_22H30 = new Date('2027-03-10T01:30:00Z') // já é quarta em UTC

describe('datas em Recife', () => {
  it('"hoje" é o dia de Recife, não o de UTC', () => {
    expect(hojeEmRecife(QUARTA_9H)).toBe('2027-03-10')
    expect(hojeEmRecife(TERCA_22H30)).toBe('2027-03-09')
    expect(horaEmRecife('2027-03-10T12:58:00+00:00')).toBe('09:58')
  })

  it('rótulos dos dias', () => {
    expect(rotuloDoDia('2027-03-10', '2027-03-10')).toBe('Hoje')
    expect(rotuloDoDia('2027-03-11', '2027-03-10')).toBe('Amanhã')
    expect(rotuloDoDia('2027-03-12', '2027-03-10')).toBe('sex 12/03')
    expect(diaPorExtenso('2027-03-12', '2027-03-10')).toBe('sexta-feira, 12/03')
    expect(diaPorExtenso('2027-03-11', '2027-03-10')).toBe('amanhã, 11/03')
    expect(diaPorExtenso('2027-03-10')).toBe('quarta-feira, 10/03')
    expect(diaDaSemana('2027-03-14')).toBe(7)
  })

  it('próximos dias abertos pulam o domingo e respeitam o horizonte', () => {
    expect(proximosDiasAbertos(CONFIG, QUARTA_9H, 5)).toEqual([
      '2027-03-10',
      '2027-03-11',
      '2027-03-12',
      '2027-03-13',
      '2027-03-15',
    ])
    expect(proximosDiasAbertos({ ...CONFIG, horizonte_dias: 1 }, QUARTA_9H)).toEqual(['2027-03-10', '2027-03-11'])
  })

  it('"Hoje" some quando o último horário começa antes de agora + antecedência', () => {
    expect(aindaHaHorarioHoje(CONFIG, QUARTA_9H)).toBe(true)
    expect(aindaHaHorarioHoje(CONFIG, QUARTA_17H10)).toBe(false)
    expect(proximosDiasAbertos(CONFIG, QUARTA_17H10, 1)).toEqual(['2027-03-11'])
  })
})

describe('formatos e mensagens', () => {
  it('preço, duração e vagas', () => {
    expect(formatarPreco(3000)).toBe('R$ 30,00')
    expect(formatarDuracao(30)).toBe('30 min')
    expect(formatarDuracao(90)).toBe('1 h 30 min')
    expect(formatarDuracao(60)).toBe('1 h')
    expect(formatarDuracao(null)).toBeNull()
    expect(vagasLivres(0)).toBe('Lotado')
    expect(vagasLivres(1)).toBe('1 vaga')
    expect(vagasLivres(3)).toBe('3 vagas')
  })

  it('409 e 422 em linguagem simples; código desconhecido usa a mensagem da API', () => {
    expect(mensagemAmigavel(new ErroApi(409, 'horario_lotado', 'x'))).toBe('Esse horário acabou de lotar, escolha outro.')
    expect(mensagemAmigavel(new ErroApi(422, 'fora_da_janela', 'x'))).toBe('Esse horário não está mais disponível. Escolha outro.')
    expect(mensagemAmigavel(new ErroApi(409, 'outro', 'Mensagem da API'))).toBe('Mensagem da API')
    expect(mensagemAmigavel(new Error('?'))).toBe('Algo deu errado. Tente de novo.')
  })
})
