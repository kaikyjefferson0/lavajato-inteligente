import { CircleAlert, CircleCheck, LoaderCircle } from 'lucide-react'
import { Link, Navigate } from 'react-router'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { mensagemDeErro } from '@/lib/api'
import { destinoDoUsuario, useUsuarioAtual } from '@/lib/auth'
import { useSaudeApi } from '@/lib/saude'
import { useTituloDaPagina } from '@/lib/titulo'

const TELAS = [
  { para: '/cliente', nome: 'Cliente', descricao: 'Agendar e acompanhar a lavagem' },
  { para: '/operador', nome: 'Operador', descricao: 'Agenda do dia, fila e entregas' },
  { para: '/admin', nome: 'Administrador', descricao: 'Ao vivo, histórico, finanças e equipe' },
] as const

function StatusApi() {
  const saude = useSaudeApi()

  if (saude.isPending) {
    return (
      <p className="flex items-center gap-2 text-muted-foreground" role="status">
        <LoaderCircle aria-hidden="true" className="size-5 motion-safe:animate-spin" />
        Verificando a API…
      </p>
    )
  }

  if (saude.isError) {
    return (
      <div className="space-y-3">
        <p
          role="alert"
          className="flex items-start gap-2 rounded-lg bg-destructive-soft p-3 text-destructive"
        >
          <CircleAlert aria-hidden="true" className="mt-0.5 size-5 shrink-0" />
          <span>
            API indisponível.
            <span className="block text-sm">{mensagemDeErro(saude.error)}</span>
          </span>
        </p>
        <Button variant="outline" onClick={() => void saude.refetch()}>
          Tentar de novo
        </Button>
      </div>
    )
  }

  return (
    <p
      role="status"
      className="flex items-center gap-2 rounded-lg bg-success-soft p-3 font-semibold text-success"
    >
      <CircleCheck aria-hidden="true" className="size-5" />
      API no ar (status: {saude.data.status})
    </p>
  )
}

/** Página inicial pública. Quem já está logado vai direto para a sua tela. */
export function Inicio() {
  const usuario = useUsuarioAtual()
  useTituloDaPagina('Início')

  if (usuario.data) return <Navigate to={destinoDoUsuario(usuario.data)} replace />

  return (
    <section aria-labelledby="titulo-pagina" className="mx-auto max-w-conteudo space-y-6">
      <div className="space-y-2">
        <h1 id="titulo-pagina" className="text-2xl font-bold tracking-tight">
          Agende a lavagem e acompanhe a fila
        </h1>
        <p className="text-muted-foreground">
          Agendamento, check-in e fila do dia para cliente, operador e administrador.
        </p>
      </div>

      <Button asChild size="lg" className="w-full sm:w-auto">
        <Link to="/login">Entrar</Link>
      </Button>

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">Status do sistema</CardTitle>
          <CardDescription className="text-sm">Resposta de GET /api/v1/health</CardDescription>
        </CardHeader>
        <CardContent>
          <StatusApi />
        </CardContent>
      </Card>

      <nav aria-labelledby="titulo-telas">
        <h2 id="titulo-telas" className="text-sm font-semibold text-muted-foreground">
          Telas (em construção)
        </h2>
        <ul className="mt-2 grid gap-2 sm:grid-cols-3">
          {TELAS.map((tela) => (
            <li key={tela.para}>
              <Link
                to={tela.para}
                className="flex min-h-toque flex-col justify-center rounded-lg border bg-card px-4 py-3 transition-colors hover:border-primary hover:bg-accent"
              >
                <span className="font-semibold">{tela.nome}</span>
                <span className="text-sm text-muted-foreground">{tela.descricao}</span>
              </Link>
            </li>
          ))}
        </ul>
      </nav>
    </section>
  )
}
