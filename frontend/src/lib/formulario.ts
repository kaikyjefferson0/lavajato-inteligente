/** Erros de um formulário por campo (`null` = campo certo). */
export type Erros<C extends string> = Partial<Record<C, string | null>>

/** Foca o primeiro campo com erro, na ordem do formulário (ids `${prefixo}-${campo}`). */
export function focarPrimeiroErro<C extends string>(
  prefixo: string,
  ordem: readonly C[],
  erros: Erros<C>,
) {
  const primeiro = ordem.find((campo) => erros[campo])
  if (primeiro) document.getElementById(`${prefixo}-${primeiro}`)?.focus()
}
