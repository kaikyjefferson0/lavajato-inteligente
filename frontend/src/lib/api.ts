/**
 * Cliente da API REST (/api/v1), sempre na mesma origem.
 *
 * - `credentials: "include"` manda o cookie de sessão (HttpOnly). O front nunca vê o token.
 * - Toda resposta de erro da API vem como {"erro": {"codigo", "mensagem"}} e vira um ErroApi.
 * - Falha de rede vira ErroApi com status 0 e código "sem_conexao".
 */

export const BASE_API = '/api/v1'

export type CorpoErro = {
  erro: { codigo: string; mensagem: string; detalhes?: unknown }
}

export class ErroApi extends Error {
  readonly status: number
  readonly codigo: string
  readonly detalhes: unknown

  constructor(status: number, codigo: string, mensagem: string, detalhes?: unknown) {
    super(mensagem)
    this.name = 'ErroApi'
    this.status = status
    this.codigo = codigo
    this.detalhes = detalhes
  }

  get naoAutenticado(): boolean {
    return this.status === 401
  }
}

function ehCorpoErro(valor: unknown): valor is CorpoErro {
  if (typeof valor !== 'object' || valor === null || !('erro' in valor)) return false
  const erro = (valor as { erro: unknown }).erro
  return (
    typeof erro === 'object' &&
    erro !== null &&
    typeof (erro as { codigo?: unknown }).codigo === 'string' &&
    typeof (erro as { mensagem?: unknown }).mensagem === 'string'
  )
}

type Metodo = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'

type Opcoes = {
  corpo?: unknown
  sinal?: AbortSignal
}

async function requisitar<T>(metodo: Metodo, caminho: string, opcoes: Opcoes = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  let body: string | undefined
  if (opcoes.corpo !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(opcoes.corpo)
  }

  let resposta: Response
  try {
    resposta = await fetch(`${BASE_API}${caminho}`, {
      method: metodo,
      headers,
      body,
      credentials: 'include',
      signal: opcoes.sinal,
    })
  } catch (erro) {
    if (erro instanceof DOMException && erro.name === 'AbortError') throw erro
    throw new ErroApi(0, 'sem_conexao', 'Sem conexão com o servidor. Tente de novo.')
  }

  if (resposta.status === 204) return undefined as T

  const texto = await resposta.text()
  let dados: unknown = undefined
  if (texto) {
    try {
      dados = JSON.parse(texto)
    } catch {
      dados = undefined
    }
  }

  if (!resposta.ok) {
    if (ehCorpoErro(dados)) {
      const { codigo, mensagem, detalhes } = dados.erro
      throw new ErroApi(resposta.status, codigo, mensagem, detalhes)
    }
    throw new ErroApi(resposta.status, 'erro_inesperado', 'Algo deu errado. Tente de novo.')
  }
  return dados as T
}

export const api = {
  get: <T>(caminho: string, opcoes?: Omit<Opcoes, 'corpo'>) => requisitar<T>('GET', caminho, opcoes),
  post: <T>(caminho: string, corpo?: unknown, opcoes?: Opcoes) =>
    requisitar<T>('POST', caminho, { ...opcoes, corpo }),
  put: <T>(caminho: string, corpo?: unknown, opcoes?: Opcoes) =>
    requisitar<T>('PUT', caminho, { ...opcoes, corpo }),
  patch: <T>(caminho: string, corpo?: unknown, opcoes?: Opcoes) =>
    requisitar<T>('PATCH', caminho, { ...opcoes, corpo }),
  delete: <T = void>(caminho: string, opcoes?: Opcoes) => requisitar<T>('DELETE', caminho, opcoes),
}

/** Mensagem amigável para qualquer erro (ErroApi ou não). */
export function mensagemDeErro(erro: unknown): string {
  if (erro instanceof ErroApi) return erro.message
  return 'Algo deu errado. Tente de novo.'
}
