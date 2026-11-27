import type { ReactNode } from 'react'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'

type Props = {
  id: string
  rotulo: string
  marcado: boolean
  aoMudar: (marcado: boolean) => void
  dica?: ReactNode
  desabilitado?: boolean
}

/**
 * Caixa de marcar com rótulo e dica. A linha inteira é o alvo de toque (≥ 44px): o rótulo também
 * marca e desmarca. Usada nos consentimentos do WhatsApp, que começam sempre desmarcados (5.1).
 */
export function CaixaDeMarcar({ id, rotulo, marcado, aoMudar, dica, desabilitado }: Props) {
  const idDica = dica ? `${id}-dica` : undefined
  return (
    <div className="flex items-start gap-3">
      <div className="flex min-h-toque items-center">
        <Checkbox
          id={id}
          checked={marcado}
          disabled={desabilitado}
          onCheckedChange={(valor) => aoMudar(valor === true)}
          aria-describedby={idDica}
        />
      </div>
      <div className="flex-1">
        <Label
          htmlFor={id}
          className="min-h-toque pt-3 pb-1 text-base leading-snug font-normal peer-disabled:opacity-100"
        >
          {rotulo}
        </Label>
        {dica && (
          <div id={idDica} className="text-sm text-muted-foreground">
            {dica}
          </div>
        )}
      </div>
    </div>
  )
}
