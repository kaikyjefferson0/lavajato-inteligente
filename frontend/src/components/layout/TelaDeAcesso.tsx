import type { ReactNode } from 'react'

type Props = {
  titulo: string
  apoio: ReactNode
  /** Conteúdo extra da coluna do texto (ex.: a conta na troca de senha). */
  detalhe?: ReactNode
  /** Só em tela larga: o que o app faz, na coluna do texto. */
  destaques?: ReactNode
  children: ReactNode
}

/**
 * Esqueleto das telas de acesso (login e troca de senha).
 *
 * No celular e no tablet: uma coluna de 448 px, centralizada. A partir de 1024 px a tela usa a
 * largura do painel (a mesma do cabeçalho): o texto fica na coluna da esquerda, alinhado com a
 * marca, e o formulário na da direita, alinhado com o menu do usuário. Antes, a coluna de 448 px
 * centralizada não se alinhava com nenhuma borda do cabeçalho em 1280 px.
 */
export function TelaDeAcesso({ titulo, apoio, detalhe, destaques, children }: Props) {
  return (
    <section
      aria-labelledby="titulo-pagina"
      className="mx-auto max-w-md lg:grid lg:max-w-none lg:grid-cols-[minmax(0,1fr)_28rem] lg:items-start lg:gap-16"
    >
      <div className="lg:pt-4">
        <h1 id="titulo-pagina" className="text-2xl font-bold tracking-tight lg:text-3xl">
          {titulo}
        </h1>
        <div className="mt-1 text-muted-foreground lg:mt-3 lg:max-w-prose lg:text-lg">{apoio}</div>
        {detalhe}
        {destaques && <div className="mt-10 hidden lg:block">{destaques}</div>}
      </div>
      <div className="mt-6 lg:mt-0">{children}</div>
    </section>
  )
}
