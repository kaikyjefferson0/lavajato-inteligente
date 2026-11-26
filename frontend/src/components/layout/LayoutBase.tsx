import { Droplets, LogOut } from 'lucide-react'
import { Link, Outlet, useNavigate } from 'react-router'
import { Button } from '@/components/ui/button'
import { Toaster } from '@/components/ui/sonner'
import { useSair, useUsuarioAtual } from '@/lib/auth'

const NOME_DO_PAPEL = { cliente: 'Cliente', operador: 'Operador', admin: 'Admin' } as const

/** Nome de quem está logado e o botão Sair. Some quando não há sessão. */
function AreaDoUsuario() {
  const usuario = useUsuarioAtual()
  const sair = useSair()
  const navegar = useNavigate()

  if (!usuario.data) return null

  return (
    <div className="flex min-w-0 items-center gap-2">
      <p className="min-w-0 text-right text-sm leading-tight">
        <span className="block truncate font-semibold">{usuario.data.nome}</span>
        <span className="block text-marca-foreground/80">{NOME_DO_PAPEL[usuario.data.papel]}</span>
      </p>
      <Button
        variant="ghost"
        size="sm"
        className="shrink-0 text-marca-foreground hover:bg-white/10 hover:text-marca-foreground focus-visible:outline-white"
        disabled={sair.isPending}
        onClick={() =>
          sair.mutate(undefined, { onSettled: () => void navegar('/login', { replace: true }) })
        }
      >
        <LogOut aria-hidden="true" className="size-5" />
        {sair.isPending ? 'Saindo…' : 'Sair'}
      </Button>
    </div>
  )
}

/**
 * Esqueleto comum das telas: link "pular para o conteúdo", faixa da marca (com o usuário
 * logado e "Sair") e área principal. Mobile-first: margem de 16px em 360px; o conteúdo
 * cresce até `max-w-painel`.
 */
export function LayoutBase() {
  return (
    <div className="flex min-h-dvh flex-col">
      <a
        href="#conteudo"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:inline-flex focus:min-h-toque focus:items-center focus:rounded-lg focus:bg-card focus:px-4 focus:font-semibold focus:text-foreground focus:shadow-md"
      >
        Pular para o conteúdo
      </a>

      <header className="bg-marca text-marca-foreground">
        <div className="mx-auto flex min-h-14 w-full max-w-painel items-center justify-between gap-3 px-gutter">
          <Link
            to="/"
            className="-ml-2 inline-flex min-h-toque shrink-0 items-center gap-2 rounded-lg px-2 font-semibold tracking-tight focus-visible:outline-white"
          >
            <span
              aria-hidden="true"
              className="grid size-8 place-items-center rounded-md bg-primary text-primary-foreground"
            >
              <Droplets className="size-5" />
            </span>
            <span className="text-lg max-[359px]:sr-only">lavajato inteligente</span>
          </Link>
          <AreaDoUsuario />
        </div>
      </header>

      <main id="conteudo" tabIndex={-1} className="flex-1 focus:outline-none">
        <div className="mx-auto w-full max-w-painel px-gutter py-6 sm:py-10">
          <Outlet />
        </div>
      </main>

      <Toaster />
    </div>
  )
}
