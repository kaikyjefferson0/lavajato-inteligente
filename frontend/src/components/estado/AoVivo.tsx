import { useEstadoDaConexao, type EstadoDaConexao } from '@/lib/tempo-real'
import { cn } from '@/lib/utils'

/**
 * Indicador discreto do tempo real no cabeçalho de /cliente, /operador e /acompanhar: "Ao vivo" ou
 * "Reconectando…". Na primeira conexão não mostra nada (evita piscar ao abrir a tela).
 * O ponto acompanha o texto (nunca só a cor); a região `status` anuncia a troca sem roubar o foco.
 */
export function AoVivo({ className, estado: proprio }: { className?: string; estado?: EstadoDaConexao }) {
  // A página pública de acompanhamento tem a própria conexão; as telas logadas usam a global.
  const global = useEstadoDaConexao()
  const estado = proprio ?? global
  const aoVivo = estado === 'ao_vivo'
  const visivel = aoVivo || estado === 'reconectando'
  return (
    <p role="status" aria-live="polite" className={cn('min-h-5 text-sm', className)}>
      {visivel && (
        <span
          className={cn(
            'inline-flex items-center gap-1.5 font-medium',
            aoVivo ? 'text-success' : 'text-warning',
          )}
        >
          <span
            aria-hidden="true"
            className={cn(
              'size-2 rounded-full',
              aoVivo ? 'bg-success' : 'bg-warning motion-safe:animate-pulse',
            )}
          />
          {aoVivo ? 'Ao vivo' : 'Reconectando…'}
        </span>
      )}
    </p>
  )
}
