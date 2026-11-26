import { describe, expect, it } from 'vitest'
import {
  digitosDoCelular,
  mascararCelular,
  validarCelular,
  validarEmail,
  validarNome,
  validarSenha,
} from './validacao'

describe('máscara do celular', () => {
  it.each([
    ['', ''],
    ['8', '(8'],
    ['81', '(81'],
    ['819', '(81) 9'],
    ['819999', '(81) 9999'],
    ['8199999', '(81) 9999-9'],
    ['8199999999', '(81) 9999-9999'],
    ['81999999999', '(81) 99999-9999'],
    ['819999999990000', '(81) 99999-9999'], // corta o excesso
    ['(81) 99999-9999', '(81) 99999-9999'], // idempotente
    ['abc81x9', '(81) 9'],
  ])('%s → %s', (entrada, esperado) => {
    expect(mascararCelular(entrada)).toBe(esperado)
  })

  it.each(['+55 81 99999-9999', '5581999999999', '081 99999-9999'])(
    'colar %s fica (81) 99999-9999',
    (colado) => {
      expect(mascararCelular(colado)).toBe('(81) 99999-9999')
      expect(digitosDoCelular(colado)).toBe('81999999999')
    },
  )

  it('DDD 55 (RS) não é confundido com o código do país', () => {
    expect(mascararCelular('55999999999')).toBe('(55) 99999-9999')
  })
})

describe('validação do celular', () => {
  it.each(['(81) 99999-9999', '81999999999', '+55 81 99999-9999'])('%s é válido', (valor) => {
    expect(validarCelular(valor)).toBeNull()
  })

  it.each([
    ['', 'Informe o celular'],
    ['(81) 9999-9999', 'Informe um celular válido com DDD'], // 10 dígitos
    ['(81) 3333-4444', 'Informe um celular válido com DDD'], // fixo
    ['(01) 99999-9999', 'Informe um celular válido com DDD'], // DDD inválido
    ['(81) 89999-9999', 'Informe um celular válido com DDD'], // não começa por 9
  ])('%s → %s', (valor, mensagem) => {
    expect(validarCelular(valor)).toBe(mensagem)
  })
})

describe('regra de senha', () => {
  it.each(['senha123', 'A1bcdefg', 'lavagem 2026', 'ação2026'])('%s é aceita', (senha) => {
    expect(validarSenha(senha)).toBeNull()
  })

  it.each([
    ['', 'Informe a senha'],
    ['abc1234', 'A senha precisa ter pelo menos 8 caracteres'],
    ['abcdefgh', 'A senha precisa ter pelo menos uma letra e um número'],
    ['12345678', 'A senha precisa ter pelo menos uma letra e um número'],
    ['a1'.repeat(65), 'A senha pode ter no máximo 128 caracteres'],
  ])('"%s" → %s', (senha, mensagem) => {
    expect(validarSenha(senha)).toBe(mensagem)
  })
})

describe('e-mail e nome', () => {
  it('aceita e-mail com espaços nas pontas', () => {
    expect(validarEmail('  ana@exemplo.com ')).toBeNull()
  })

  it.each(['', 'ana', 'ana@', 'ana@exemplo', 'a b@c.com'])('"%s" é recusado', (email) => {
    expect(validarEmail(email)).not.toBeNull()
  })

  it('nome precisa de 2 letras', () => {
    expect(validarNome('   ')).toBe('Informe o nome')
    expect(validarNome(' A ')).toBe('O nome precisa ter pelo menos 2 letras')
    expect(validarNome('Ana')).toBeNull()
  })
})
