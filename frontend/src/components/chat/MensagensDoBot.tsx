import { Ban, Check, Copy, Droplets } from 'lucide-react'
import { useEffect, useId, useRef, useState } from 'react'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { formatarPreco, horaEmRecife } from '@/lib/agenda'
import { formatarChave } from '@/lib/pix'
import { useMensagens, type MensagemDoBot, type PixDaMensagem } from '@/lib/tempo-real'

export const TITULO_CARRO_PRONTO = '✓ Carro pronto — lavajato inteligente'

/**
 * "Carro pronto" chegou: vibração curta (se o aparelho tiver) e, com a aba em segundo plano, o
 * título da aba muda até a pessoa voltar. Sem som e sem notificação push (seção 13).
 */
function avisarCarroPronto(): () => void {
  if (typeof navigator.vibrate === 'function') navigator.vibrate(200)
  if (document.visibilityState !== 'hidden') return () => {}
  const antes = document.title
  document.title = TITULO_CARRO_PRONTO
  const restaurar = () => {
    document.removeEventListener('visibilitychange', aoVoltar)
    if (document.title === TITULO_CARRO_PRONTO) document.title = antes
  }
  const aoVoltar = () => {
    if (document.visibilityState === 'visible') restaurar()
  }
  document.addEventListener('visibilitychange', aoVoltar)
  return restaurar
}

/** Avisa só das mensagens que chegaram com a tela aberta (abrir a tela depois não vibra). */
function useAvisoDeCarroPronto(itens: MensagemDoBot[] | undefined) {
  const conhecidas = useRef<Set<number> | null>(null)
  const restaurar = useRef<(() => void) | null>(null)

  useEffect(() => {
    if (!itens) return
    if (conhecidas.current === null) {
      conhecidas.current = new Set(itens.map((m) => m.id))
      return
    }
    // O "carro pronto" foi desfeito: o título da aba não pode continuar dizendo que está pronto.
    if (itens.some((m) => m.tipo === 'concluiu' && m.retirada)) {
      restaurar.current?.()
      restaurar.current = null
    }
    const novas = itens.filter((m) => !conhecidas.current!.has(m.id))
    for (const m of novas) conhecidas.current.add(m.id)
    if (novas.some((m) => m.tipo === 'concluiu' && !m.retirada)) {
      restaurar.current?.()
      restaurar.current = avisarCarroPronto()
    }
  }, [itens])

  useEffect(() => () => restaurar.current?.(), [])
}

/**
 * Copia só a chave (normalizada, sem pontuação), com o toast "Chave PIX copiada". Se o navegador
 * não deixar copiar, mostra a chave num campo já selecionado, para copiar pelo menu do aparelho.
 */
function CopiarChavePix({ pix }: { pix: PixDaMensagem }) {
  const id = useId()
  const [manual, setManual] = useState(false)
  // Confirmação no próprio botão (além do toast) por 2 s; depois volta a "Copiar chave PIX".
  const [copiada, setCopiada] = useState(false)
  const campo = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (!copiada) return
    const voltar = setTimeout(() => setCopiada(false), 2000)
    return () => clearTimeout(voltar)
  }, [copiada])

  useEffect(() => {
    if (!manual) return
    campo.current?.focus()
    campo.current?.select()
  }, [manual])

  async function copiar() {
    try {
      if (!navigator.clipboard?.writeText) throw new Error('sem área de transferência')
      // Alguns navegadores deixam a cópia pendurada (permissão, aba sem foco): depois de 2 s sem
      // resposta, mostra a chave para copiar à mão em vez de não acontecer nada.
      await Promise.race([
        navigator.clipboard.writeText(pix.chave),
        new Promise((_, falhar) => setTimeout(() => falhar(new Error('a cópia não respondeu')), 2000)),
      ])
      setCopiada(true)
      toast.success('Chave PIX copiada')
    } catch {
      setManual(true)
    }
  }

  if (manual) {
    return (
      <div className="mt-3 space-y-1.5">
        <label htmlFor={`${id}-chave`} className="text-sm font-semibold">
          Chave PIX
        </label>
        <input
          id={`${id}-chave`}
          ref={campo}
          readOnly
          value={pix.chave}
          onFocus={(e) => e.currentTarget.select()}
          aria-describedby={`${id}-dica`}
          className="numeros h-11 w-full rounded-lg border border-input bg-background px-3 text-base select-all focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        />
        <p id={`${id}-dica`} className="text-sm text-muted-foreground">
          O navegador não deixou copiar. A chave está selecionada: copie pelo menu do aparelho.
        </p>
      </div>
    )
  }
  return (
    <Button type="button" size="lg" className="mt-3 w-full sm:w-auto" onClick={() => void copiar()}>
      {copiada ? <Check aria-hidden="true" className="size-5" /> : <Copy aria-hidden="true" className="size-5" />}
      {copiada ? 'Chave copiada' : 'Copiar chave PIX'}
    </Button>
  )
}

/** O id do painel de pagamento: o cartão de status tem um link "Ver a chave PIX" para ele. */
export const ID_DO_PAGAMENTO = 'pagamento-pix'

/**
 * O que a pessoa precisa para pagar, fora do meio da frase: o valor em destaque, para quem e a
 * chave. Vale para quem volta do app do banco e só quer conferir o valor.
 */
function Pagamento({ pix, valorCentavos }: { pix: PixDaMensagem; valorCentavos: number | null }) {
  return (
    <div
      id={ID_DO_PAGAMENTO}
      tabIndex={-1}
      role="group"
      aria-label="Pagamento por PIX"
      className="mt-3 rounded-md border-t border-border pt-3 focus:outline-2 focus:outline-offset-4 focus:outline-ring"
    >
      <dl className="grid grid-cols-[auto_1fr] items-baseline gap-x-4 gap-y-1">
        {valorCentavos !== null && (
          <>
            <dt className="text-sm text-muted-foreground">Valor</dt>
            <dd className="numeros text-2xl font-bold tracking-tight">{formatarPreco(valorCentavos)}</dd>
          </>
        )}
        <dt className="text-sm text-muted-foreground">Para</dt>
        <dd className="font-semibold break-words">{pix.nome}</dd>
        <dt className="text-sm text-muted-foreground">Chave</dt>
        <dd className="numeros break-all">{formatarChave(pix.tipo, pix.chave)}</dd>
      </dl>
      <CopiarChavePix pix={pix} />
    </div>
  )
}

function Balao({ mensagem, valorCentavos }: { mensagem: MensagemDoBot; valorCentavos: number | null }) {
  return (
    <li className="flex items-start gap-2.5">
      <span
        aria-hidden="true"
        className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary"
      >
        <Droplets className="size-4" />
      </span>
      <div className="min-w-0 max-w-[36rem] flex-1 rounded-2xl rounded-tl-sm bg-muted px-4 py-3">
        <p className="flex items-baseline justify-between gap-3 text-sm">
          <span className="font-semibold">Lava-jato</span>
          <time dateTime={mensagem.criado_em} className="numeros text-muted-foreground">
            {horaEmRecife(mensagem.criado_em)}
          </time>
        </p>
        {mensagem.retirada ? (
          // O operador desfez: a mensagem não some em silêncio (o cliente pode já ter pago).
          <div className="mt-1 space-y-1">
            <p className="flex items-start gap-2 text-muted-foreground">
              <Ban aria-hidden="true" className="mt-1 size-4 shrink-0" />
              Esta mensagem foi cancelada pelo lava-jato.
            </p>
            {mensagem.tipo === 'iniciou' && mensagem.com_pix && (
              <p className="font-medium">Se você já fez o PIX, avise no balcão.</p>
            )}
          </div>
        ) : (
          // Texto como texto (o React põe em textContent); as quebras de linha do modelo ficam.
          <p className="mt-1 break-words whitespace-pre-line">{mensagem.texto}</p>
        )}
        {mensagem.tipo === 'iniciou' && !mensagem.retirada && mensagem.pix && (
          <Pagamento pix={mensagem.pix} valorCentavos={valorCentavos} />
        )}
      </div>
    </li>
  )
}

/**
 * Seção "Mensagens" do /cliente (seção 13): a conversa do bot do pedido ativo, embaixo do cartão
 * de status. A lista é uma região `log` (aria-live polite): só as mensagens novas são lidas, sem
 * tirar o foco de onde a pessoa está. A retirada (o operador desfez) fica no lugar, como cancelada.
 */
export function MensagensDoBot({
  atendimentoId,
  valorCentavos,
}: {
  atendimentoId: number
  /** O preço da lavagem, para o painel de pagamento (o mesmo valor que entrou na frase). */
  valorCentavos: number | null
}) {
  const mensagens = useMensagens(true)
  // Só as do pedido na tela: uma mensagem de outro atendimento nunca aparece aqui.
  const itens = mensagens.data?.filter((m) => m.atendimento_id === atendimentoId)
  useAvisoDeCarroPronto(itens)
  const vazio = !itens?.length

  return (
    <section aria-labelledby="mensagens-titulo" className="mt-6 rounded-xl border bg-card p-4 shadow-sm sm:p-6">
      <h2 id="mensagens-titulo" className="text-lg font-bold tracking-tight">
        Mensagens
      </h2>
      {/* A região existe desde o início (vazia), para o leitor de tela anunciar a primeira que chegar. */}
      {/* O `log` fica em volta da lista (no próprio <ol> ele apagaria a semântica de lista). */}
      <div role="log" aria-live="polite" aria-labelledby="mensagens-titulo" className="mt-3">
        <ol className="space-y-3">
          {itens?.map((m) => <Balao key={m.id} mensagem={m} valorCentavos={valorCentavos} />)}
        </ol>
      </div>
      {vazio && <p className="mt-2 text-muted-foreground">As mensagens do lava-jato aparecem aqui.</p>}
    </section>
  )
}
