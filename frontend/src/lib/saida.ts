/**
 * Pergunta de saída: uma tela com alterações não salvas registra aqui como perguntar "Sair sem
 * salvar?". Quem sai sem navegar primeiro (o "Sair" do menu, que encerra a sessão antes de ir para
 * /login) consulta `podeSair()`; a navegação comum é segurada pelo `useBlocker` da própria tela.
 */

type Pergunta = () => Promise<boolean>

let pergunta: Pergunta | null = null

/** A tela registra a pergunta enquanto tem alteração pendente (e `null` quando não tem mais). */
export function registrarPerguntaDeSaida(nova: Pergunta | null) {
  pergunta = nova
}

/** true = pode sair (não há alteração pendente, ou a pessoa confirmou). */
export function podeSair(): Promise<boolean> {
  return pergunta ? pergunta() : Promise.resolve(true)
}
