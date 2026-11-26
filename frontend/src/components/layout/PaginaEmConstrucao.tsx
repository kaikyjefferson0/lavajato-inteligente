import type { ReactNode } from 'react'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'

type Props = {
  titulo: string
  acaoPrincipal: string
  chegaNoPr: string
  children?: ReactNode
}

/** Tela reservada: mostra o que ela vai fazer e em qual PR isso chega. Sem regra de negócio. */
export function PaginaEmConstrucao({ titulo, acaoPrincipal, chegaNoPr, children }: Props) {
  return (
    <section aria-labelledby="titulo-pagina" className="mx-auto max-w-conteudo">
      <h1 id="titulo-pagina" className="text-2xl font-bold tracking-tight">
        {titulo}
      </h1>
      <Card className="mt-6">
        <CardHeader>
          <CardTitle className="text-lg">Ainda em construção</CardTitle>
          <CardDescription className="text-base">
            Ação principal desta tela: <strong className="text-foreground">{acaoPrincipal}</strong>.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-base text-muted-foreground">
          <p>
            Chega no PR <span className="font-semibold text-foreground">{chegaNoPr}</span>.
          </p>
          {children}
        </CardContent>
      </Card>
    </section>
  )
}
