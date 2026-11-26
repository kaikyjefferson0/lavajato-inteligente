import { Construction } from 'lucide-react'
import { useTituloDaPagina } from '@/lib/titulo'

type Props = { titulo: string }

/** Tela logada reservada: só o título e "Em construção". O conteúdo chega nos próximos PRs. */
export function PaginaEmConstrucao({ titulo }: Props) {
  useTituloDaPagina(titulo)
  return (
    <section aria-labelledby="titulo-pagina" className="mx-auto max-w-conteudo">
      <h1 id="titulo-pagina" className="text-2xl font-bold tracking-tight">
        {titulo}
      </h1>
      <p className="mt-4 flex items-center gap-2 rounded-lg border bg-card p-4 text-muted-foreground">
        <Construction aria-hidden="true" className="size-5 shrink-0" />
        Em construção
      </p>
    </section>
  )
}
