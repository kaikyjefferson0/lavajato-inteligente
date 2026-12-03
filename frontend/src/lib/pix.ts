/**
 * Chave PIX do lava-jato (seção 13): máscara, validação e formatação por tipo. As mesmas regras de
 * backend/app/modulos/configuracoes/pix.py; o front só antecipa o erro, quem decide é a API.
 *
 * Guardada normalizada (o que o banco do cliente aceita colar): celular em E.164, e-mail em
 * minúsculas, CPF/CNPJ só dígitos, aleatória em minúsculas. O "Copiar chave PIX" copia essa forma.
 */

import { digitosDoCelular, mascararCelular, validarCelular, validarEmail } from './validacao'

export type TipoPix = 'celular' | 'email' | 'cpf_cnpj' | 'aleatoria'

export const TIPOS_PIX: { valor: TipoPix; rotulo: string }[] = [
  { valor: 'celular', rotulo: 'Celular' },
  { valor: 'email', rotulo: 'E-mail' },
  { valor: 'cpf_cnpj', rotulo: 'CPF ou CNPJ' },
  { valor: 'aleatoria', rotulo: 'Chave aleatória' },
]

export function ehTipoPix(valor: string): valor is TipoPix {
  return TIPOS_PIX.some((t) => t.valor === valor)
}

/** Teclado e preenchimento de cada tipo (o celular abre o teclado de telefone, e assim por diante). */
export const TECLADO: Record<TipoPix, { inputMode: 'tel' | 'email' | 'numeric' | 'text'; placeholder: string }> = {
  celular: { inputMode: 'tel', placeholder: '(81) 99999-9999' },
  email: { inputMode: 'email', placeholder: 'pix@exemplo.com' },
  cpf_cnpj: { inputMode: 'numeric', placeholder: '000.000.000-00' },
  aleatoria: { inputMode: 'text', placeholder: '123e4567-e89b-12d3-a456-426614174000' },
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/

function digitosVerificadoresOk(digitos: string, pesos: number[][]): boolean {
  const base = digitos.length - pesos.length
  return pesos.every((doDigito, posicao) => {
    const corpo = digitos.slice(0, base + posicao)
    const soma = [...corpo].reduce((total, d, i) => total + Number(d) * doDigito[i]!, 0)
    const resto = soma % 11
    return Number(digitos[base + posicao]) === (resto < 2 ? 0 : 11 - resto)
  })
}

export function cpfValido(digitos: string): boolean {
  if (!/^\d{11}$/.test(digitos) || new Set(digitos).size === 1) return false
  return digitosVerificadoresOk(digitos, [
    [10, 9, 8, 7, 6, 5, 4, 3, 2],
    [11, 10, 9, 8, 7, 6, 5, 4, 3, 2],
  ])
}

export function cnpjValido(digitos: string): boolean {
  if (!/^\d{14}$/.test(digitos) || new Set(digitos).size === 1) return false
  const primeiro = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
  return digitosVerificadoresOk(digitos, [primeiro, [6, ...primeiro]])
}

function mascararCpfCnpj(valor: string): string {
  const d = valor.replace(/\D/g, '').slice(0, 14)
  if (d.length <= 11) {
    // 000.000.000-00, progressivo
    return d.replace(/^(\d{3})(\d)/, '$1.$2').replace(/^(\d{3})\.(\d{3})(\d)/, '$1.$2.$3').replace(/\.(\d{3})(\d{1,2})$/, '.$1-$2')
  }
  // 00.000.000/0000-00
  return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8, 12)}${d.length > 12 ? `-${d.slice(12)}` : ''}`
}

/** Chave aleatória: só hexadecimal, em minúsculas, com os hífens no lugar (8-4-4-4-12). */
function mascararAleatoria(valor: string): string {
  const h = valor.toLowerCase().replace(/[^0-9a-f]/g, '').slice(0, 32)
  const partes = [h.slice(0, 8), h.slice(8, 12), h.slice(12, 16), h.slice(16, 20), h.slice(20)]
  return partes.filter(Boolean).join('-')
}

/** Máscara enquanto digita, conforme o tipo. */
export function mascararChave(tipo: TipoPix | '', valor: string): string {
  switch (tipo) {
    case 'celular':
      return mascararCelular(valor)
    case 'cpf_cnpj':
      return mascararCpfCnpj(valor)
    case 'aleatoria':
      return mascararAleatoria(valor)
    case 'email':
      return valor.replace(/\s/g, '').slice(0, 120)
    default:
      return valor
  }
}

/** A mensagem do erro do campo "Chave", ou null. */
export function validarChave(tipo: TipoPix | '', valor: string): string | null {
  const texto = valor.trim()
  if (!texto) return 'Informe a chave PIX'
  switch (tipo) {
    case 'celular':
      return validarCelular(texto) ? 'Informe um celular válido com DDD, como (81) 99999-9999' : null
    case 'email':
      return validarEmail(texto) ? 'Informe um e-mail válido, como pix@exemplo.com' : null
    case 'cpf_cnpj': {
      const d = texto.replace(/\D/g, '')
      return (d.length === 11 && cpfValido(d)) || (d.length === 14 && cnpjValido(d)) ? null : 'Informe um CPF ou CNPJ válido'
    }
    case 'aleatoria':
      return UUID.test(texto.toLowerCase())
        ? null
        : 'Informe a chave aleatória completa, como 123e4567-e89b-12d3-a456-426614174000'
    default:
      return 'Escolha o tipo da chave PIX'
  }
}

export function validarNomeDoPix(valor: string): string | null {
  const nome = valor.trim().replace(/\s+/g, ' ')
  return nome.length < 2 || nome.length > 80 ? 'Informe o nome de quem recebe o PIX (de 2 a 80 letras)' : null
}

/** A forma guardada pela API (a mesma que o botão "Copiar chave PIX" copia). */
export function normalizarChave(tipo: TipoPix, valor: string): string {
  const texto = valor.trim()
  switch (tipo) {
    case 'celular':
      return `+55${digitosDoCelular(texto)}`
    case 'email':
      return texto.toLowerCase()
    case 'cpf_cnpj':
      return texto.replace(/\D/g, '')
    case 'aleatoria':
      return texto.toLowerCase()
  }
}

/** A chave com pontuação, para ler (a mesma `formatar_chave` do backend). */
export function formatarChave(tipo: TipoPix | '', chave: string): string {
  if (tipo === 'celular' && /^\+55\d{11}$/.test(chave)) return mascararCelular(chave)
  if (tipo === 'cpf_cnpj' && /^\d{11}$|^\d{14}$/.test(chave)) return mascararCpfCnpj(chave)
  return chave
}

/** A frase que o bot põe no lugar de {pix} (a mesma `texto_do_pix` do backend). */
export function fraseDoPix(valor: string, tipo: TipoPix, chave: string, nome: string): string {
  return `Se quiser adiantar o pagamento: chave PIX ${formatarChave(tipo, chave)}, em nome de ${nome.trim().replace(/\s+/g, ' ')} (${valor}).`
}
