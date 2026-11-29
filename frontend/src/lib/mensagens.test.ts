import { describe, expect, it } from 'vitest'
import { montarMensagem, usaVariavel } from './mensagens'

describe('montarMensagem (as regras do backend)', () => {
  const modelo = 'Olá, {nome}! A lavagem do seu {modelo} ({placa}) começou. {previsao}\n{pix}'

  it('troca as variáveis e tira a linha que ficou vazia', () => {
    expect(montarMensagem(modelo, { nome: 'Ana', modelo: 'Gol', placa: 'ABC1D23' })).toBe(
      'Olá, Ana! A lavagem do seu Gol (ABC1D23) começou.',
    )
  })

  it('mantém a linha do PIX quando há PIX', () => {
    expect(montarMensagem(modelo, { nome: 'Ana', modelo: 'Gol', placa: 'ABC1D23', pix: 'Faça seu PIX.' })).toBe(
      'Olá, Ana! A lavagem do seu Gol (ABC1D23) começou.\nFaça seu PIX.',
    )
  })

  it('variável desconhecida e chave solta ficam como estão', () => {
    expect(montarMensagem('Oi {apelido} {', {})).toBe('Oi {apelido} {')
  })

  it('usaVariavel diz se o modelo tem {pix}', () => {
    expect(usaVariavel(modelo, 'pix')).toBe(true)
    expect(usaVariavel('Lavagem concluída!', 'pix')).toBe(false)
  })
})
