import { Droplets } from 'lucide-react'
import { Link, Outlet } from 'react-router'
import { Toaster } from '@/components/ui/sonner'

/**
 * Esqueleto comum das 4 telas: link "pular para o conteúdo", faixa da marca e área principal.
 * Mobile-first: margem lateral de 16px em 360px; o conteúdo cresce até `max-w-painel`.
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
        <div className="mx-auto flex min-h-14 w-full max-w-painel items-center px-gutter">
          <Link
            to="/"
            className="-ml-2 inline-flex min-h-toque items-center gap-2 rounded-lg px-2 font-semibold tracking-tight focus-visible:outline-white"
          >
            <span
              aria-hidden="true"
              className="grid size-8 place-items-center rounded-md bg-primary text-primary-foreground"
            >
              <Droplets className="size-5" />
            </span>
            <span className="text-lg">lavajato inteligente</span>
          </Link>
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
