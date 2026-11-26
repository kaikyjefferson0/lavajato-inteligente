/**
 * Validação dos formulários de conta. As mesmas regras do back-end
 * (backend/app/modulos/usuarios/regras.py): o front só antecipa o erro, quem decide é a API.
 * Cada função devolve a mensagem do erro ou `null` quando o valor está certo.
 */

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/

export function validarEmail(email: string): string | null {
  const valor = email.trim()
  if (!valor) return 'Informe o e-mail'
  if (!EMAIL.test(valor)) return 'Informe um e-mail válido, como nome@exemplo.com'
  return null
}

export function validarSenha(senha: string): string | null {
  if (!senha) return 'Informe a senha'
  if (senha.length < 8) return 'A senha precisa ter pelo menos 8 caracteres'
  if (senha.length > 128) return 'A senha pode ter no máximo 128 caracteres'
  if (!/\p{L}/u.test(senha) || !/\d/.test(senha)) {
    return 'A senha precisa ter pelo menos uma letra e um número'
  }
  return null
}

export function validarNome(nome: string): string | null {
  const valor = nome.trim()
  if (valor.length < 2) return 'Informe o nome'
  if (valor.length > 80) return 'O nome pode ter no máximo 80 caracteres'
  return null
}

/** Só os dígitos nacionais (DDD + número), sem o 55 do país nem o 0 de operadora. */
export function digitosDoCelular(valor: string): string {
  let digitos = valor.replace(/\D/g, '')
  if (valor.trim().startsWith('+') || (digitos.length > 11 && digitos.startsWith('55'))) {
    digitos = digitos.replace(/^55/, '')
  }
  return digitos.replace(/^0/, '').slice(0, 11)
}

/** Máscara progressiva: "8" → "(8", "8199" → "(81) 99", "81999999999" → "(81) 99999-9999". */
export function mascararCelular(valor: string): string {
  const d = digitosDoCelular(valor)
  if (d.length === 0) return ''
  if (d.length <= 2) return `(${d}`
  const ddd = d.slice(0, 2)
  const resto = d.slice(2)
  if (resto.length <= 4) return `(${ddd}) ${resto}`
  if (resto.length <= 8) return `(${ddd}) ${resto.slice(0, 4)}-${resto.slice(4)}`
  return `(${ddd}) ${resto.slice(0, 5)}-${resto.slice(5)}`
}

export function validarCelular(valor: string): string | null {
  const d = digitosDoCelular(valor)
  if (!d) return 'Informe o celular'
  // DDD de 11 a 99 e celular de 9 dígitos começando por 9.
  if (!/^[1-9][1-9]9\d{8}$/.test(d)) return 'Informe um celular válido com DDD'
  return null
}
