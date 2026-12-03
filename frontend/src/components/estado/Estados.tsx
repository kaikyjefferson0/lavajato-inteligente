import { CircleAlert, RotateCw } from 'lucide-react'
import type { ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

/** Bloco cinza no lugar do conteúdo enquanto carrega. O leitor de tela ouve só o `rotulo`. */
export function Esqueleto({ className }: { className?: string }) {
  return <div aria-hidden="true" className={cn('rounded-lg bg-muted motion-safe:animate-pulse', className)} />
}

/** Região de carregamento: anuncia "Carregando…" uma vez e mostra os esqueletos. */
export function Carregando({ rotulo, children }: { rotulo: string; children: ReactNode }) {
  return (
    <div role="status" aria-live="polite" className="space-y-3">
      <span className="sr-only">{rotulo}</span>
      {children}
    </div>
  )
}

/** Erro ao carregar uma lista ou cartão: texto e "Tentar de novo". */
export function ErroAoCarregar({
  mensagem,
  aoTentarDeNovo,
  tentando = false,
}: {
  mensagem: string
  aoTentarDeNovo: () => void
  tentando?: boolean
}) {
  return (
    <div role="alert" className="flex flex-col gap-3 rounded-xl border bg-card p-4 sm:flex-row sm:items-center">
      <p className="flex flex-1 items-start gap-2 font-medium text-destructive">
        <CircleAlert aria-hidden="true" className="mt-0.5 size-5 shrink-0" />
        {mensagem}
      </p>
      <Button variant="outline" onClick={aoTentarDeNovo} aria-disabled={tentando || undefined}>
        <RotateCw aria-hidden="true" className={cn('size-5', tentando && 'motion-safe:animate-spin')} />
        Tentar de novo
      </Button>
    </div>
  )
}

/** Lista vazia: diz o que falta e, se houver, a ação para resolver. */
export function Vazio({ titulo, texto, acao }: { titulo: string; texto?: string; acao?: ReactNode }) {
  return (
    <div className="rounded-xl border border-dashed bg-card p-6 text-center">
      <p className="font-semibold">{titulo}</p>
      {texto && <p className="mt-1 text-muted-foreground">{texto}</p>}
      {acao && <div className="mt-4 flex justify-center">{acao}</div>}
    </div>
  )
}
