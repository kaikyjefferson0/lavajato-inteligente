import { ChevronDown, Droplets, KeyRound, LogOut, UserRound } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { Link, Outlet, useLocation, useNavigate } from 'react-router'
import { toast } from 'sonner'
import { podeSair } from '@/lib/saida'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Toaster } from '@/components/ui/sonner'
import {
  destinoDoUsuario,
  ROTA_TROCAR_SENHA,
  useSair,
  useUsuarioAtual,
  type Usuario,
} from '@/lib/auth'

// Rótulos da interface. O valor técnico na API continua "admin".
const NOME_DO_PAPEL = { cliente: 'Cliente', operador: 'Operador', admin: 'Administrador' } as const

/** Menu de quem está logado: nome e papel no botão; e-mail, "Meu perfil" (cliente), "Trocar senha" e "Sair" dentro. */
function MenuDoUsuario({ usuario }: { usuario: Usuario }) {
  const sair = useSair()
  const navegar = useNavigate()
  const { pathname } = useLocation()
  const { nome, email, papel } = usuario

  return (
    <DropdownMenu>
      <DropdownMenuTrigger className="-mr-2 inline-flex min-h-toque min-w-0 items-center gap-2 rounded-lg px-2 text-left hover:bg-white/10 focus-visible:outline-white data-[state=open]:bg-white/10">
        <span className="min-w-0 text-sm leading-tight">
          <span className="block max-w-[14rem] truncate font-semibold sm:max-w-60">{nome}</span>{' '}
          {/* O espaço acima separa nome e papel no nome acessível ("Ana Lima Cliente"). */}
          <span className="block text-marca-foreground/80">{NOME_DO_PAPEL[papel]}</span>
        </span>
        <ChevronDown aria-hidden="true" className="size-5 shrink-0" />
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="end"
        className="max-w-[calc(100vw-2rem)]"
        // Os itens navegam para outra tela: o foco vai para o título dela (useFocoNoTituloAoNavegar),
        // e não de volta para este botão, senão o leitor de tela não anuncia a chegada.
        onCloseAutoFocus={(evento) => evento.preventDefault()}
      >
        {/* O nome já está no botão; aqui vai o e-mail inteiro, quebrando a linha se precisar. */}
        <DropdownMenuLabel className="break-all text-muted-foreground">{email}</DropdownMenuLabel>
        <DropdownMenuSeparator />
        {papel === 'cliente' && pathname !== '/perfil' && (
          <DropdownMenuItem onSelect={() => void navegar('/perfil')}>
            <UserRound aria-hidden="true" />
            Meu perfil
          </DropdownMenuItem>
        )}
        {pathname !== ROTA_TROCAR_SENHA && (
          <DropdownMenuItem onSelect={() => void navegar(ROTA_TROCAR_SENHA)}>
            <KeyRound aria-hidden="true" />
            Trocar senha
          </DropdownMenuItem>
        )}
        <DropdownMenuItem
          disabled={sair.isPending}
          onSelect={() =>
            // Com alteração não salva (ex.: Configurações do admin), pergunta antes de encerrar a sessão.
            void podeSair().then(
              (ok) =>
                ok &&
                sair.mutate(undefined, {
                  onSettled: () => {
                    toast('Você saiu da conta')
                    void navegar('/login', { replace: true })
                  },
                }),
            )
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
 * A cada troca de tela (não na primeira carga), leva o foco para o título da tela nova: o leitor
 * de tela anuncia onde a pessoa chegou e o próximo Tab começa no conteúdo, não no fim da página.
 */
function useFocoNoTituloAoNavegar() {
  const { pathname } = useLocation()
  const primeira = useRef(true)

  useEffect(() => {
    if (primeira.current) {
      primeira.current = false
      return
    }
    const quadro = requestAnimationFrame(() => {
      const alvo =
        document.querySelector<HTMLElement>('main h1') ?? document.getElementById('conteudo')
      if (!alvo) return
      if (alvo.tagName === 'H1') alvo.tabIndex = -1
      alvo.focus()
    })
    return () => cancelAnimationFrame(quadro)
  }, [pathname])
}

/**
 * Esqueleto comum das telas: link "pular para o conteúdo", faixa da marca (com o menu do
 * usuário logado: "Trocar senha" e "Sair") e área principal. Mobile-first: margem de 16px
 * em 360px; o conteúdo cresce até `max-w-painel`.
 */
export function LayoutBase() {
  const usuario = useUsuarioAtual().data ?? null
  useFocoNoTituloAoNavegar()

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
            // Logado, a marca leva à tela do papel (e não à página inicial pública).
            to={usuario ? destinoDoUsuario(usuario) : '/'}
            className="-ml-2 inline-flex min-h-toque shrink-0 items-center gap-2 rounded-lg px-2 font-semibold tracking-tight focus-visible:outline-white"
          >
            <span
              aria-hidden="true"
              className="grid size-8 place-items-center rounded-md bg-primary text-primary-foreground"
            >
              <Droplets className="size-5" />
            </span>
            {/* No celular logado, o nome da pessoa vale mais que o do app: a marca vira só o ícone. */}
            <span className={usuario ? 'text-lg max-sm:sr-only' : 'text-lg max-[359px]:sr-only'}>
              lavajato inteligente
            </span>
          </Link>
          {/* Na troca obrigatória o próprio formulário tem a saída ("Sair e entrar com outra conta"). */}
          {usuario && !usuario.deve_trocar_senha && <MenuDoUsuario usuario={usuario} />}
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
