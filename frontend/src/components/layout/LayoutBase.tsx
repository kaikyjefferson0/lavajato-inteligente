import { ChevronDown, Droplets, KeyRound, LogOut } from 'lucide-react'
import { Link, Outlet, useNavigate } from 'react-router'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Toaster } from '@/components/ui/sonner'
import { ROTA_TROCAR_SENHA, useSair, useUsuarioAtual } from '@/lib/auth'

const NOME_DO_PAPEL = { cliente: 'Cliente', operador: 'Operador', admin: 'Admin' } as const

/** Menu de quem está logado: nome e papel no botão; "Trocar senha" e "Sair" dentro. */
function MenuDoUsuario() {
  const usuario = useUsuarioAtual()
  const sair = useSair()
  const navegar = useNavigate()

  if (!usuario.data) return null
  const { nome, email, papel } = usuario.data

  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        className="-mr-2 inline-flex min-h-toque min-w-0 items-center gap-2 rounded-lg px-2 text-left hover:bg-white/10 focus-visible:outline-white data-[state=open]:bg-white/10"
      >
        <span className="min-w-0 text-sm leading-tight">
          <span className="block max-w-[9.5rem] truncate font-semibold sm:max-w-60">{nome}</span>{' '}
          {/* O espaço acima separa nome e papel no nome acessível ("Ana Lima Cliente"). */}
          <span className="block text-marca-foreground/80">{NOME_DO_PAPEL[papel]}</span>
        </span>
        <ChevronDown aria-hidden="true" className="size-5 shrink-0" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuLabel>
          <span className="block truncate font-semibold text-foreground">{nome}</span>
          <span className="block truncate text-muted-foreground">{email}</span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={() => void navegar(ROTA_TROCAR_SENHA)}>
          <KeyRound aria-hidden="true" />
          Trocar senha
        </DropdownMenuItem>
        <DropdownMenuItem
          variant="destructive"
          disabled={sair.isPending}
          onSelect={() =>
            sair.mutate(undefined, { onSettled: () => void navegar('/login', { replace: true }) })
          }
        >
          <LogOut aria-hidden="true" />
          {sair.isPending ? 'Saindo…' : 'Sair'}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

/**
 * Esqueleto comum das telas: link "pular para o conteúdo", faixa da marca (com o menu do
 * usuário logado: "Trocar senha" e "Sair") e área principal. Mobile-first: margem de 16px
 * em 360px; o conteúdo cresce até `max-w-painel`.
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
          <MenuDoUsuario />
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
