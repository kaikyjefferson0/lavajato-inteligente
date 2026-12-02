import { describe, expect, it } from 'vitest'
import {
  descreverPeriodo,
  diasNoPeriodo,
  formatarData,
  formatarMinutos,
  formatarReais,
  periodoDoAtalho,
  porcentagem,
  validarPeriodo,
} from '@/lib/relatorios'

describe('relatórios', () => {
  it('atalhos terminam hoje e contam o dia de hoje', () => {
    expect(periodoDoAtalho('hoje', '2027-03-10')).toEqual({ de: '2027-03-10', ate: '2027-03-10' })
    expect(periodoDoAtalho('7', '2027-03-10')).toEqual({ de: '2027-03-04', ate: '2027-03-10' })
    expect(periodoDoAtalho('30', '2027-03-01')).toEqual({ de: '2027-01-31', ate: '2027-03-01' })
    expect(diasNoPeriodo(periodoDoAtalho('30', '2027-03-10'))).toBe(30)
  })

  it('valida o período com as regras da API', () => {
    expect(validarPeriodo({ de: '2027-03-10', ate: '2027-03-10' })).toBeNull()
    expect(validarPeriodo({ de: '2027-02-01', ate: '2027-03-03' })).toBeNull() // 31 dias
    expect(validarPeriodo({ de: '2027-02-01', ate: '2027-03-04' })).toBe('Escolha um período de até 31 dias.')
    expect(validarPeriodo({ de: '2027-03-10', ate: '2027-03-09' })).toBe(
      'A data final precisa ser igual ou depois da inicial.',
    )
    expect(validarPeriodo({ de: '', ate: '2027-03-09' })).toBe('Escolha as duas datas.')
  })

  it('formata reais, datas, minutos e porcentagens', () => {
    expect(formatarReais(0)).toBe('R$ 0,00')
    expect(formatarReais(533333)).toBe('R$ 5.333,33')
    expect(formatarData('2027-03-01')).toBe('01/03/2027')
    expect(descreverPeriodo({ de: '2027-03-04', ate: '2027-03-10' })).toBe('04/03/2027 a 10/03/2027')
    expect(descreverPeriodo({ de: '2027-03-10', ate: '2027-03-10' })).toBe('10/03/2027')
    expect(formatarMinutos(null)).toBe('—')
    expect(formatarMinutos(45)).toBe('45 min')
    expect(formatarMinutos(60)).toBe('1 h')
    expect(formatarMinutos(65)).toBe('1 h 05 min')
    expect(porcentagem(1, 3)).toBe('33%')
    expect(porcentagem(0, 0)).toBe('0%')
  })
})
