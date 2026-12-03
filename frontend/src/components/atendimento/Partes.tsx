/**
 * Peças do cartão de atendimento usadas no /operador e na aba Ao vivo do /admin: carro e placa,
 * selos Novo/Retorno e Balcão e a previsão de término.
 */
import { CarFront, Clock, Repeat, Sparkles, TriangleAlert } from 'lucide-react'
import { ItensComPonto } from '@/components/texto/ItensComPonto'
import { Badge } from '@/components/ui/badge'
import { horaEmRecife, type Atendimento, type Previsto } from '@/lib/agenda'
import { cn } from '@/lib/utils'

export function DadosDoCarro({ atendimento }: { atendimento: Atendimento }) {
  return (
    <p className="flex items-start gap-x-2 text-muted-foreground">
      <CarFront aria-hidden="true" className="mt-1 size-4 shrink-0" />
      {/* Quando a linha quebra, o "·" não abre a linha nova (ItensComPonto). */}
      <ItensComPonto
        className="min-w-0"
        itens={[
          atendimento.modelo,
          <span key="placa" className="numeros font-semibold whitespace-nowrap text-foreground">
            {atendimento.placa}
          </span>,
          atendimento.servico_nome,
        ]}
      />
    </p>
  )
}

/** Selo "Novo" ou "Retorno": o texto diz, a cor e o ícone só reforçam. */
export function SeloDaVisita({ atendimento }: { atendimento: Atendimento }) {
  if (atendimento.cliente_novo === null) return null
  return atendimento.cliente_novo ? (
    <Badge variant="info">
      <Sparkles aria-hidden="true" />
      Novo
    </Badge>
  ) : (
    <Badge variant="secondary">
      <Repeat aria-hidden="true" />
      Retorno
    </Badge>
  )
}

export function Selos({ atendimento }: { atendimento: Atendimento }) {
  return (
    <>
      <SeloDaVisita atendimento={atendimento} />
      {atendimento.origem === 'balcao' && <Badge variant="outline">Balcão</Badge>}
    </>
  )
}

/**
 * Previsão de término (seção 8), igual na Fila, em Em lavagem e no Próximo da fila: "Termina ~14:35"
 * com o relógio (o leitor de tela ouve "Termina por volta das 14:35"), ou o selo "Passou do tempo".
 */
export function Termino({ previsto, atrasado, className }: Previsto & { className?: string }) {
  if (atrasado) {
    return (
      <Badge variant="alerta" className={className}>
        <TriangleAlert aria-hidden="true" />
        Passou do tempo
      </Badge>
    )
  }
  if (!previsto) return null
  return (
    <p className={cn('flex items-center gap-1.5 font-medium', className)}>
      <Clock aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
      <span>
        Termina <span aria-hidden="true">~</span>
        <span className="sr-only">por volta das </span>
        <span className="numeros">{horaEmRecife(previsto)}</span>
      </span>
    </p>
  )
}
