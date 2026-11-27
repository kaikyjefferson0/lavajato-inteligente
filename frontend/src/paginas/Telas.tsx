import { Link } from 'react-router'
import { PaginaEmConstrucao } from '@/components/layout/PaginaEmConstrucao'
import { Button } from '@/components/ui/button'
import { useTituloDaPagina } from '@/lib/titulo'

export function Cliente() {
  return <PaginaEmConstrucao titulo="Minha lavagem" />
}

export function Operador() {
  return <PaginaEmConstrucao titulo="Operação" />
}

export function Admin() {
  return <PaginaEmConstrucao titulo="Painel do administrador" />
}

export function NaoEncontrada() {
  useTituloDaPagina('Página não encontrada')
  return (
    <section aria-labelledby="titulo-pagina" className="mx-auto max-w-conteudo space-y-4">
      <h1 id="titulo-pagina" className="text-2xl font-bold tracking-tight">
        Página não encontrada
      </h1>
      <p className="text-muted-foreground">O endereço não existe ou mudou.</p>
      <Button asChild>
        <Link to="/">Voltar ao início</Link>
      </Button>
    </section>
  )
}
