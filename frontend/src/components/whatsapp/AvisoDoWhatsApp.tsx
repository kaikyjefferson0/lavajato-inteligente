import {
  Ban,
  Check,
  CheckCheck,
  Clock,
  FlaskConical,
  MessageCircle,
  TriangleAlert,
  type LucideIcon,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import type { Atendimento, AvisoWhatsApp, ModoDoWhatsApp, StatusDoAviso, TipoDeAviso } from '@/lib/agenda'
import { linkDeReserva, mostrarReserva } from '@/lib/whatsapp'
import { cn } from '@/lib/utils'

/**
 * Status do último aviso por WhatsApp no card do operador (seção 12). Sempre ícone + texto: o
 * "lida" (✓✓ azul) também diz "lido" por escrito, e nenhum status depende só da cor.
 */
const STATUS: Record<StatusDoAviso, { icone: LucideIcon; texto: string; cor: string }> = {
  pendente: { icone: Clock, texto: 'Enviando aviso…', cor: 'text-muted-foreground' },
  // Modo console: a mensagem só foi para o log. Não pode parecer que chegou ao cliente.
  registrada: { icone: FlaskConical, texto: 'Modo teste: envie pelo botão', cor: 'text-warning' },
  enviada: { icone: Check, texto: 'Aviso enviado', cor: 'text-muted-foreground' },
  entregue: { icone: CheckCheck, texto: 'Aviso entregue', cor: 'text-muted-foreground' },
  lida: { icone: CheckCheck, texto: 'Aviso lido', cor: 'text-primary' },
  falhou: { icone: TriangleAlert, texto: 'Aviso não enviado', cor: 'text-destructive' },
  ignorada: { icone: Ban, texto: 'Aviso não enviado', cor: 'text-muted-foreground' },
}

const DO_AVISO: Record<TipoDeAviso, string> = {
  iniciou: 'de início',
  concluiu: 'de pronto',
  entrega: 'de entrega',
}

export function AvisoDoWhatsApp({
  atendimento,
  aviso,
  modo,
  descritor,
  className,
}: {
  atendimento: Atendimento
  aviso: AvisoWhatsApp | null | undefined
  modo: ModoDoWhatsApp
  /** id do texto que identifica o carro (placa e nome), para o nome acessível do botão. */
  descritor: string
  className?: string
}) {
  const status = aviso?.status ? STATUS[aviso.status] : null
  const link = mostrarReserva(modo, aviso) ? linkDeReserva(atendimento, aviso) : null
  if (!status && !link) return null
  const qual = aviso?.tipo ? ` ${DO_AVISO[aviso.tipo]}` : ''
  const comMotivo = (aviso?.status === 'falhou' || aviso?.status === 'ignorada') && aviso.erro
  const Icone = status?.icone

  const rotulo = status && Icone && (
    <span className={cn('inline-flex items-center gap-1.5 text-sm font-medium', status.cor)}>
      <Icone aria-hidden="true" className="size-4 shrink-0" />
      <span>
        <span className="sr-only">WhatsApp{qual}: </span>
        {status.texto}
      </span>
    </span>
  )

  return (
    <div className={cn('flex flex-col gap-2', className)}>
      {rotulo && (
        <div className="space-y-0.5">
          {comMotivo ? (
            <TooltipProvider>
              <Tooltip>
                {/* Focável: o teclado abre o tooltip com a mensagem inteira da Meta. */}
                <TooltipTrigger asChild>
                  <button type="button" className="-mx-1 rounded-md px-1 text-left">
                    {rotulo}
                  </button>
                </TooltipTrigger>
                <TooltipContent side="top">{aviso.erro}</TooltipContent>
              </Tooltip>
            </TooltipProvider>
          ) : (
            <p>{rotulo}</p>
          )}
          {/* O motivo também fica na tela: no celular o tooltip não abre com o toque. */}
          {comMotivo && <p className="line-clamp-2 text-sm text-muted-foreground">{aviso.erro}</p>}
        </div>
      )}
      {link && (
        <Button asChild variant="outline" size="lg" className="w-full sm:w-auto sm:self-start">
          <a href={link} target="_blank" rel="noopener noreferrer" aria-describedby={descritor}>
            <MessageCircle aria-hidden="true" className="size-5" />
            Enviar pelo WhatsApp
            <span className="sr-only"> (abre em outra aba)</span>
          </a>
        </Button>
      )}
    </div>
  )
}
