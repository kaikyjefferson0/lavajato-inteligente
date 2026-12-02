/**
 * Montagem da mensagem do bot para a prévia do admin: as mesmas regras de `montar` em
 * backend/app/modulos/mensagens/textos.py (a API monta a mensagem de verdade).
 *
 * - Só as variáveis permitidas são trocadas; um `{` solto ou uma variável desconhecida fica como está.
 * - Espaços repetidos viram um, e cada linha perde os espaços das pontas.
 * - Uma linha que só tinha variáveis vazias some (não fica uma linha em branco).
 */

export const VARIAVEIS = ['nome', 'placa', 'modelo', 'tipo_lavagem', 'valor', 'previsao', 'pix', 'link', 'hora'] as const

export type Variavel = (typeof VARIAVEIS)[number]

const VARIAVEL = /\{([A-Za-z_][A-Za-z0-9_]*)\}/g

function permitida(nome: string): nome is Variavel {
  return (VARIAVEIS as readonly string[]).includes(nome)
}

export function usaVariavel(modelo: string, variavel: Variavel): boolean {
  return [...modelo.matchAll(VARIAVEL)].some((m) => m[1] === variavel)
}

export function montarMensagem(modelo: string, valores: Partial<Record<Variavel, string>>): string {
  const linhas: string[] = []
  for (const linha of modelo.split('\n')) {
    const tinhaVariavel = new RegExp(VARIAVEL.source).test(linha)
    const montada = linha
      .replace(VARIAVEL, (inteira, nome: string) => (permitida(nome) ? (valores[nome] ?? '') : inteira))
      .replace(/[ \t]{2,}/g, ' ')
      .trim()
    if (tinhaVariavel && !montada) continue
    linhas.push(montada)
  }
  return linhas.join('\n').replace(/^\n+|\n+$/g, '')
}
