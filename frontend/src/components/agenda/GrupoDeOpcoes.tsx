import { CircleAlert, CircleCheck } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

export type Opcao = {
  valor: string
  conteudo: ReactNode
  desabilitada?: boolean
}

type Props = {
  /** Prefixo dos ids; o primeiro rádio é `${id}-primeiro` (para focar no erro). */
  id: string
  nome: string
  legenda: string
  valor: string | null
  aoMudar: (valor: string) => void
  opcoes: Opcao[]
  erro?: string | null
  /** Classes do grid (colunas por largura). */
  className?: string
  /** Classes de cada cartão (altura, alinhamento). */
  classeDaOpcao?: string
}

/**
 * Escolha única em cartões: tipo de lavagem, data e horário.
 *
 * Por baixo são rádios nativos (fieldset + legend): Tab entra no grupo, as setas trocam a escolha,
 * os desabilitados (horário lotado) ficam de fora sozinhos e o leitor de tela anuncia "1 de 6".
 * O cartão inteiro é o rótulo, então qualquer ponto dele é alvo de toque.
 */
export function GrupoDeOpcoes({
  id,
  nome,
  legenda,
  valor,
  aoMudar,
  opcoes,
  erro,
  className,
  classeDaOpcao,
}: Props) {
  const idErro = `${id}-erro`
  const primeiraHabilitada = opcoes.find((o) => !o.desabilitada)?.valor
  // Sem escolha ainda, o Tab precisa cair num rádio habilitado (o 1º do grupo pode estar lotado).
  const focavel = valor ?? primeiraHabilitada

  return (
    <fieldset className="min-w-0 space-y-2" aria-describedby={erro ? idErro : undefined}>
      <legend className="mb-2 text-base font-semibold">{legenda}</legend>
      <div className={cn('grid gap-2', className)}>
        {opcoes.map((opcao) => (
          <label
            key={opcao.valor}
            className={cn(
              'relative flex min-h-toque cursor-pointer rounded-xl border bg-card px-3 py-2 transition-colors',
              'hover:border-primary has-checked:border-primary has-checked:bg-accent has-checked:ring-1 has-checked:ring-primary',
              'has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-ring',
              'has-disabled:cursor-not-allowed has-disabled:border-dashed has-disabled:bg-muted has-disabled:text-muted-foreground has-disabled:hover:border-border',
              erro && 'border-destructive',
              classeDaOpcao,
            )}
          >
            <input
              type="radio"
              name={nome}
              value={opcao.valor}
              id={opcao.valor === focavel ? `${id}-primeiro` : undefined}
              checked={valor === opcao.valor}
              disabled={opcao.desabilitada}
              onChange={() => aoMudar(opcao.valor)}
              aria-describedby={erro ? idErro : undefined}
              className="peer sr-only"
            />
            {/* O escolhido não depende só da cor: ganha um check no canto. */}
            <CircleCheck
              aria-hidden="true"
              className="absolute top-1 right-1 hidden size-4 fill-primary text-primary-foreground peer-checked:block"
            />
            {opcao.conteudo}
          </label>
        ))}
      </div>
      <p id={idErro} aria-live="polite" className="text-sm font-medium text-destructive empty:hidden">
        {erro && (
          <span className="flex items-start gap-1.5">
            <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
            {erro}
          </span>
        )}
      </p>
    </fieldset>
  )
}
