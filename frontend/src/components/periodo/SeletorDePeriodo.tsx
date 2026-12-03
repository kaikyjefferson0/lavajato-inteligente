import { useId } from 'react'
import { GrupoDeOpcoes } from '@/components/agenda/GrupoDeOpcoes'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { MAXIMO_DE_DIAS, type Atalho, type EscolhaDePeriodo } from '@/lib/relatorios'

const ATALHOS: { valor: Atalho; nome: string }[] = [
  { valor: 'hoje', nome: 'Hoje' },
  { valor: '7', nome: 'Últimos 7 dias' },
  { valor: '30', nome: 'Últimos 30 dias' },
  { valor: 'personalizado', nome: 'Personalizado' },
]

/**
 * Período em cartões de rádio (Hoje, 7 dias, 30 dias, Personalizado). O personalizado abre "De" e
 * "Até" (`type=date`, até hoje) e mostra o erro antes de pedir à API. Usado em Finanças e Histórico;
 * o estado vem de `usePeriodo`.
 */
export function SeletorDePeriodo({
  hoje,
  atalho,
  personalizado,
  aoMudarAtalho,
  aoMudarPersonalizado,
  erro,
}: Omit<EscolhaDePeriodo, 'periodo'>) {
  const id = useId()
  const idErro = `${id}-erro`
  return (
    <div className="space-y-3">
      <GrupoDeOpcoes
        id={`${id}-atalho`}
        nome={`${id}-atalho`}
        legenda="Período"
        valor={atalho}
        aoMudar={(valor) => aoMudarAtalho(valor as Atalho)}
        opcoes={ATALHOS.map((a) => ({
          valor: a.valor,
          conteudo: <span className="flex w-full items-center justify-center pr-3 text-center font-medium">{a.nome}</span>,
        }))}
        className="grid-cols-2 sm:grid-cols-4"
      />
      {atalho === 'personalizado' && (
        <div className="space-y-1.5">
          <div className="grid grid-cols-2 gap-3 sm:max-w-md">
            {(['de', 'ate'] as const).map((campo) => (
              <div key={campo} className="space-y-1.5">
                <Label htmlFor={`${id}-${campo}`} className="text-sm font-semibold">
                  {campo === 'de' ? 'De' : 'Até'}
                </Label>
                <Input
                  id={`${id}-${campo}`}
                  type="date"
                  max={hoje}
                  value={personalizado[campo]}
                  onChange={(e) => aoMudarPersonalizado({ ...personalizado, [campo]: e.target.value })}
                  aria-invalid={erro ? true : undefined}
                  aria-describedby={erro ? `${id}-dica ${idErro}` : `${id}-dica`}
                  className="numeros"
                />
              </div>
            ))}
          </div>
          <p id={`${id}-dica`} className="text-sm text-muted-foreground">
            Até {MAXIMO_DE_DIAS} dias.
          </p>
          <p id={idErro} aria-live="polite" className="text-sm font-medium text-destructive empty:hidden">
            {erro}
          </p>
        </div>
      )}
    </div>
  )
}
