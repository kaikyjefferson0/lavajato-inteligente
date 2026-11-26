import { CircleAlert, LoaderCircle } from 'lucide-react'
import { Button } from '@/components/ui/button'

/** Erro da API numa linha, perto do botão. role=alert: anunciado assim que aparece. */
export function ErroDoEnvio({ mensagem }: { mensagem: string | null }) {
  if (!mensagem) return null
  return (
    <p
      role="alert"
      className="flex items-start gap-2 rounded-lg bg-destructive-soft px-3 py-2.5 text-sm font-medium text-destructive"
    >
      <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
      {mensagem}
    </p>
  )
}

type PropsBotao = {
  enviando: boolean
  texto: string
  textoEnviando: string
  /**
   * Avisa que o envio começou (pointerdown vem antes do blur do campo). Assim o erro do blur
   * não aparece, não empurra o botão para baixo e o toque não cai no vazio.
   */
  aoPressionar: () => void
}

/**
 * Botão principal do formulário: largura toda, 48px, spinner e texto de progresso no envio.
 * Durante o envio usa aria-disabled (e não disabled): o botão continua focável, então o foco
 * do teclado não cai no <body> quando a resposta chega. O formulário ignora um segundo envio.
 */
export function BotaoEnviar({ enviando, texto, textoEnviando, aoPressionar }: PropsBotao) {
  return (
    <Button
      type="submit"
      size="lg"
      className="w-full aria-disabled:cursor-wait aria-disabled:bg-primary-hover"
      aria-disabled={enviando || undefined}
      aria-busy={enviando || undefined}
      onPointerDown={aoPressionar}
    >
      {enviando && <LoaderCircle aria-hidden="true" className="size-5 motion-safe:animate-spin" />}
      {enviando ? textoEnviando : texto}
    </Button>
  )
}
