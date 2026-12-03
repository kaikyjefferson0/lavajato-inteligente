import {
  Banknote,
  CalendarClock,
  CarFront,
  Check,
  ChevronDown,
  CircleCheck,
  Clock,
  Copy,
  CreditCard,
  HandCoins,
  Landmark,
  MessageCircle,
  Play,
  Plus,
  QrCode,
  Repeat,
  Search,
  Sparkles,
  Timer,
  TriangleAlert,
  Undo2,
  UserX,
  X,
} from 'lucide-react'
import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { toast } from 'sonner'
import { CartoesDeServico, SeloDeStatus } from '@/components/agenda/Escolhas'
import { GrupoDeOpcoes } from '@/components/agenda/GrupoDeOpcoes'
import { AoVivo } from '@/components/estado/AoVivo'
import { ItensComPonto } from '@/components/texto/ItensComPonto'
import { AvisoDoWhatsApp } from '@/components/whatsapp/AvisoDoWhatsApp'
import { useTempoReal } from '@/lib/tempo-real'
import { ErroApi } from '@/lib/api'
import { Carregando, ErroAoCarregar, Esqueleto, Vazio } from '@/components/estado/Estados'
import { CaixaDeMarcar } from '@/components/formulario/CaixaDeMarcar'
import { Campo } from '@/components/formulario/Campo'
import { BotaoEnviar, ErroDoEnvio } from '@/components/formulario/Envio'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog'
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import {
  diaPorExtenso,
  formatarPreco,
  FORMAS_DE_PAGAMENTO,
  haQuantoTempo,
  hojeEmRecife,
  horaEmRecife,
  mensagemAmigavel,
  minutosDesde,
  MOTIVO_DA_FILA,
  ordinal,
  prontoDesde,
  trechoDePlaca,
  useAtendimentosDoDia,
  useCadastrarBalcao,
  useEntregar,
  useFilaDaEquipe,
  useIniciarProximo,
  useMudarStatus,
  useServicos,
  type Atendimento,
  type CarroLavando,
  type FormaPagamento,
  type ModoDoWhatsApp,
  type ItemDaOrdem,
  type Previsto,
  type ProntoParaEntrega,
} from '@/lib/agenda'
import { errosDeCampo } from '@/lib/auth'
import { focarPrimeiroErro, type Erros } from '@/lib/formulario'
import { useTituloDaPagina } from '@/lib/titulo'
import { cn } from '@/lib/utils'
import {
  digitosDoCelular,
  mascararCelular,
  mascararPlaca,
  validarCelular,
  validarModelo,
  validarNome,
  validarPlaca,
} from '@/lib/validacao'

type Aba = 'agenda' | 'fila' | 'lavagem' | 'prontos'

function DadosDoCarro({ atendimento }: { atendimento: Atendimento }) {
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

function Item({ inicio, children, acoes }: { inicio: ReactNode; children: ReactNode; acoes?: ReactNode }) {
  return (
    <li className="flex flex-col gap-3 rounded-xl border bg-card p-4 shadow-xs sm:flex-row sm:items-center sm:gap-4">
      <div className="flex flex-1 items-start gap-4">
        <div className="w-16 shrink-0 text-center">{inicio}</div>
        <div className="min-w-0 flex-1 space-y-1">{children}</div>
      </div>
      {acoes && <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:gap-2">{acoes}</div>}
    </li>
  )
}

function ConfirmarNaoCompareceu({
  atendimento,
  aoConfirmar,
  enviando,
  descritor,
}: {
  atendimento: Atendimento
  aoConfirmar: (fechar: () => void) => void
  enviando: boolean
  descritor: string
}) {
  const [aberto, setAberto] = useState(false)
  return (
    <AlertDialog open={aberto} onOpenChange={setAberto}>
      <AlertDialogTrigger asChild>
        <Button variant="ghost" className="text-muted-foreground" aria-describedby={descritor}>
          <UserX aria-hidden="true" className="size-5" />
          Não compareceu
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent className="data-[size=default]:max-w-[calc(100%-2rem)] data-[size=default]:sm:max-w-md">
        <AlertDialogHeader className="place-items-start text-left">
          <AlertDialogTitle className="text-xl leading-snug font-bold">
            {atendimento.nome_cliente} não compareceu?
          </AlertDialogTitle>
          <AlertDialogDescription className="text-base">
            {atendimento.modelo}, placa <span className="numeros font-semibold text-foreground">{atendimento.placa}</span>
            , marcado para as {atendimento.horario_agendado}. O horário fica livre para outra pessoa e isso não pode
            ser desfeito.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter className="flex-col">
          <AlertDialogCancel size="lg">Voltar</AlertDialogCancel>
          <Button
            variant="destructive"
            size="lg"
            aria-disabled={enviando || undefined}
            aria-busy={enviando || undefined}
            onClick={() => aoConfirmar(() => setAberto(false))}
          >
            {enviando ? 'Salvando…' : 'Marcar não compareceu'}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

/**
 * Foca o próximo "Chegou" da lista (ou o resumo "Já passaram"): o botão tocado some depois da ação.
 * O do atendimento que acabou de mudar fica de fora, mesmo que a lista ainda não tenha atualizado.
 */
function focarProximaAcao(area: HTMLElement | null, feito: number) {
  // O próximo "Chegou"; sem nenhum, o resumo "Já passaram (n)", que é para onde o cliente foi.
  const proximo =
    area?.querySelector<HTMLElement>(`[data-acao="chegou"]:not([data-atendimento="${feito}"])`) ??
    area?.querySelector<HTMLElement>('summary')
  ;(proximo ?? area)?.focus()
}

/** Quem já chegou, faltou ou cancelou: fica no fim, recolhido, para a lista de cima ser só de quem falta chegar. */
function JaPassaram({ itens, aberto }: { itens: Atendimento[]; aberto: boolean }) {
  if (itens.length === 0) return null
  return (
    <details open={aberto || undefined} className="group rounded-xl border bg-card">
      <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-2 rounded-xl px-4 py-2 font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
        <span>
          Já passaram <span className="numeros">({itens.length})</span>
        </span>
        <ChevronDown aria-hidden="true" className="size-5 transition-transform group-open:rotate-180 motion-reduce:transition-none" />
      </summary>
      <ul className="space-y-3 px-4 pb-4" aria-label="Já passaram">
        {itens.map((a) => (
          <Item key={a.id} inicio={<span className="numeros text-xl font-bold text-muted-foreground">{a.horario_agendado}</span>}>
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-lg font-semibold">{a.nome_cliente}</p>
              <SeloDeStatus status={a.status} />
            </div>
            <DadosDoCarro atendimento={a} />
          </Item>
        ))}
      </ul>
    </details>
  )
}

function AgendaDoDia({ itens, buscando }: { itens: Atendimento[]; buscando: boolean }) {
  const id = useId()
  const mudar = useMudarStatus()
  const lista = useRef<HTMLDivElement>(null)
  const [emAndamento, setEmAndamento] = useState<number | null>(null)
  // Depois de um "Chegou" ou "Não compareceu" que deu certo: o id a focar quando a lista mostrar a
  // mudança. Um objeto novo a cada ação (o mesmo id pode voltar depois de um Desfazer); `focado`
  // marca o pedido já atendido.
  const [focarDepois, setFocarDepois] = useState<{ id: number } | null>(null)
  const focado = useRef<{ id: number } | null>(null)
  const agendados = itens.filter((a) => a.origem === 'app' && a.horario_agendado)
  const paraChegar = agendados.filter((a) => a.status === 'agendado')
  const passaram = agendados.filter((a) => a.status !== 'agendado')
  // "Não compareceu" só a partir do horário marcado (a API recusa antes): ninguém está atrasado ainda.
  const agora = horaEmRecife(new Date())

  // O foco só se move quando a lista já mostra a mudança (o atendimento saiu de "para chegar"). Com a
  // lista velha na tela, o resumo "Já passaram" ainda não existe e o foco cairia no contêiner: a
  // ordem entre a resposta, o recarregamento da lista e a renderização não é garantida.
  useEffect(() => {
    if (focarDepois === null || focado.current === focarDepois) return
    if (itens.some((a) => a.id === focarDepois.id && a.status === 'agendado')) return
    focado.current = focarDepois
    focarProximaAcao(lista.current, focarDepois.id)
  }, [focarDepois, itens])

  /** aguardando → agendado. Usa a promessa: o toast pode ser tocado depois de trocar de aba. */
  function desfazerChegada(atendimento: Atendimento) {
    mudar
      .mutateAsync({ id: atendimento.id, status: 'agendado', statusAtual: 'aguardando' })
      .then(
        () => toast(`Chegada desfeita — ${atendimento.nome_cliente} voltou para a agenda`),
        (erro: unknown) => toast.error(mensagemAmigavel(erro)),
      )
  }

  function acao(atendimento: Atendimento, status: 'aguardando' | 'nao_compareceu', depois?: () => void) {
    if (mudar.isPending) return
    setEmAndamento(atendimento.id)
    mudar.mutate(
      { id: atendimento.id, status, statusAtual: atendimento.status },
      {
        onSuccess: () => {
          if (status === 'aguardando') {
            // "Chegou" na linha errada é o engano mais comum do balcão: 10 s para desfazer
            // (a API aceita até 2 min depois do check-in).
            toast(`Chegada registrada — ${atendimento.nome_cliente}`, {
              duration: 10_000,
              action: { label: 'Desfazer', onClick: () => desfazerChegada(atendimento) },
            })
          } else {
            toast(`${atendimento.nome_cliente} marcado como não compareceu`)
          }
          depois?.()
        },
        onError: (erro) => {
          toast.error(mensagemAmigavel(erro))
          depois?.()
        },
        onSettled: (_dados, erro) => {
          setEmAndamento(null)
          // No erro a lista pode não mudar (ex.: 409 com o status já mudado por outra pessoa): foca agora.
          if (erro) requestAnimationFrame(() => focarProximaAcao(lista.current, atendimento.id))
          else setFocarDepois({ id: atendimento.id })
        },
      },
    )
  }

  if (agendados.length === 0) {
    return <Vazio titulo="Nenhum agendamento para hoje" texto="Quem chegar sem agendar entra pelo botão Cliente no balcão." />
  }

  return (
    <div ref={lista} tabIndex={-1} className="space-y-4 focus:outline-none">
      {paraChegar.length === 0 ? (
        <Vazio titulo="Ninguém para chegar" texto="Todos os agendados de hoje já chegaram, faltaram ou cancelaram." />
      ) : (
        <ul className="space-y-3" aria-label="Agenda do dia">
          {paraChegar.map((a) => {
            const enviando = emAndamento === a.id
            // Os botões repetem em toda linha: o nome e a hora dizem de quem é cada um.
            const descritor = `${id}-${a.id}`
            return (
              <Item
                key={a.id}
                inicio={<span className="numeros text-xl font-bold">{a.horario_agendado}</span>}
                acoes={
                  a.status === 'agendado' ? (
                    <>
                      <Button
                        size="lg"
                        className="sm:min-w-36"
                        data-acao="chegou"
                        data-atendimento={a.id}
                        aria-describedby={descritor}
                        aria-disabled={enviando || undefined}
                        aria-busy={enviando || undefined}
                        onClick={() => acao(a, 'aguardando')}
                      >
                        <Check aria-hidden="true" className="size-5" />
                        {enviando ? 'Salvando…' : 'Chegou'}
                      </Button>
                      {a.horario_agendado !== null && agora >= a.horario_agendado && (
                        <ConfirmarNaoCompareceu
                          atendimento={a}
                          enviando={enviando}
                          descritor={descritor}
                          aoConfirmar={(fechar) => acao(a, 'nao_compareceu', fechar)}
                        />
                      )}
                    </>
                  ) : undefined
                }
              >
                <div className="flex flex-wrap items-center gap-2">
                  <p id={descritor} className="text-lg font-semibold">
                    {a.nome_cliente}
                    <span className="sr-only">, {a.horario_agendado}</span>
                  </p>
                  <SeloDeStatus status={a.status} />
                </div>
                <DadosDoCarro atendimento={a} />
              </Item>
            )
          })}
        </ul>
      )}
      {/* Com a busca ativa, abre: o carro procurado pode estar só aqui. */}
      <JaPassaram key={buscando ? 'buscando' : 'normal'} itens={passaram} aberto={buscando} />
    </div>
  )
}

/** Selo "Novo" ou "Retorno": o texto diz, a cor e o ícone só reforçam. */
function SeloDaVisita({ atendimento }: { atendimento: Atendimento }) {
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

function Selos({ atendimento }: { atendimento: Atendimento }) {
  return (
    <>
      <SeloDaVisita atendimento={atendimento} />
      {atendimento.origem === 'balcao' && <Badge variant="outline">Balcão</Badge>}
    </>
  )
}

/** O "agora" que muda a cada minuto (para "lavando há 12 min"). */
function useAgoraPorMinuto() {
  const [agora, setAgora] = useState(() => new Date())
  useEffect(() => {
    const relogio = setInterval(() => setAgora(new Date()), 60_000)
    return () => clearInterval(relogio)
  }, [])
  return agora
}

/** O cartão tocado some depois da ação: o foco vai para o próximo botão igual (ou a lista). */
function focarProximo(lista: HTMLElement | null, acao: string, feito: number) {
  requestAnimationFrame(() => {
    const proximo = lista?.querySelector<HTMLElement>(`[data-acao="${acao}"]:not([data-atendimento="${feito}"])`)
    ;(proximo ?? lista)?.focus()
  })
}

/** Sempre no topo: quem é o próximo, por quê, e a ação principal da tela. */
function ProximoDaFila({ fila }: { fila: ReturnType<typeof useFilaDaEquipe> }) {
  const id = useId()
  const iniciar = useIniciarProximo()
  const mudar = useMudarStatus()
  const cartao = useRef<HTMLDivElement>(null)
  // O próximo mudou (outro operador, um check-in, um evento): conta as trocas para realçar o
  // cartão e anunciar quem é agora. A primeira carga não conta.
  const idDoProximo = fila.data ? (fila.data.ordem[0]?.atendimento.id ?? null) : undefined
  const [visto, setVisto] = useState<number | null | undefined>(undefined)
  const [trocas, setTrocas] = useState(0)
  if (idDoProximo !== undefined && idDoProximo !== visto) {
    if (visto !== undefined) setTrocas((n) => n + 1)
    setVisto(idDoProximo)
  }

  if (fila.isPending) {
    return (
      <Carregando rotulo="Carregando o próximo da fila…">
        <Esqueleto className="h-40" />
      </Carregando>
    )
  }
  if (fila.isError) {
    return (
      <ErroAoCarregar
        mensagem={`Não deu para carregar a fila. ${mensagemAmigavel(fila.error)}`}
        aoTentarDeNovo={() => void fila.refetch()}
        tentando={fila.isFetching}
      />
    )
  }
  const { ordem, em_lavagem: lavando, vagas } = fila.data
  const proximo = ordem[0]
  const cheias = lavando.length >= vagas
  const anuncio =
    trocas === 0
      ? ''
      : proximo
        ? `Próximo da fila agora: ${proximo.atendimento.nome_cliente}, ${proximo.atendimento.placa}.`
        : 'Ninguém esperando na fila.'

  function aoIniciar() {
    // aria-disabled (não disabled) deixa o botão focável e o motivo é lido; o toque é ignorado aqui.
    if (iniciar.isPending || cheias || !proximo) return
    iniciar
      // O carro que o operador está vendo: se a fila mudou no instante do toque, a API recusa.
      .mutateAsync(proximo.atendimento.id)
      .then(
        (a) =>
          // O carro errado na vaga é corrigível na hora: 10 s aqui, a API aceita até 2 min.
          toast(`Lavagem iniciada — ${a.nome_cliente} (${a.placa})`, {
            duration: 10_000,
            action: {
              label: 'Desfazer',
              onClick: () =>
                void mudar.mutateAsync({ id: a.id, status: 'aguardando', statusAtual: 'em_lavagem' }).then(
                  () => toast(`Início desfeito — ${a.nome_cliente} voltou para a fila`),
                  (erro: unknown) => toast.error(mensagemAmigavel(erro)),
                ),
            },
          }),
        (erro: unknown) =>
          // A tela já buscou a fila de novo (onSettled): o novo próximo aparece realçado e anunciado.
          toast.error(
            erro instanceof ErroApi && erro.codigo === 'status_mudou'
              ? 'A fila mudou. Confira o próximo antes de iniciar.'
              : mensagemAmigavel(erro),
          ),
      )
      .finally(() =>
        // Se era o último da fila, o botão some: o foco vai para o cartão, não para o <body>.
        requestAnimationFrame(() => {
          if (!cartao.current?.contains(document.activeElement)) cartao.current?.focus()
        }),
      )
  }

  return (
    <Card
      ref={cartao}
      tabIndex={-1}
      role="region"
      aria-labelledby={`${id}-titulo`}
      className="relative gap-4 border-primary/40 p-4 focus:outline-none sm:p-5"
    >
      {trocas > 0 && (
        // Realce de um instante: a chave nova reinicia a animação a cada troca.
        <span
          key={trocas}
          aria-hidden="true"
          data-realce
          className="pointer-events-none absolute inset-0 rounded-xl bg-primary/10 opacity-0 ring-2 ring-primary [animation:realce-que-some_1.8s_ease-out]"
        />
      )}
      {/* Fora do realce: o leitor de tela ouve quem é o próximo agora, sem mover o foco. */}
      <p aria-live="polite" className="sr-only">
        {anuncio}
      </p>
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0 space-y-1">
          <h2 id={`${id}-titulo`} className="text-base font-semibold text-muted-foreground">
            Próximo da fila
          </h2>
          {proximo ? (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-xl font-bold">{proximo.atendimento.nome_cliente}</p>
                <Selos atendimento={proximo.atendimento} />
              </div>
              <DadosDoCarro atendimento={proximo.atendimento} />
              <p className="font-medium text-primary">{MOTIVO_DA_FILA[proximo.motivo]}</p>
              <Termino previsto={proximo.previsto} atrasado={false} />
            </>
          ) : (
            <>
              <p className="text-xl font-bold">Ninguém esperando</p>
              <p className="text-muted-foreground">Quando um cliente chegar, toque em Chegou na Agenda do dia.</p>
            </>
          )}
        </div>
        {proximo && (
          <div className="flex shrink-0 flex-col gap-2 sm:items-end">
            <Button
              size="lg"
              className={cn("h-14 w-full text-lg sm:w-56", cheias && "bg-muted text-muted-foreground hover:bg-muted")}
              aria-disabled={cheias || iniciar.isPending || undefined}
              aria-busy={iniciar.isPending || undefined}
              aria-describedby={cheias ? `${id}-vagas` : undefined}
              onClick={aoIniciar}
            >
              <Play aria-hidden="true" className="size-5" />
              {iniciar.isPending ? 'Iniciando…' : 'Iniciar lavagem'}
            </Button>
            {cheias && (
              <p id={`${id}-vagas`} className="text-sm font-medium text-warning">
                Todas as vagas estão ocupadas ({lavando.length} de {vagas})
              </p>
            )}
          </div>
        )}
      </div>
    </Card>
  )
}

function SemResultado({ busca }: { busca: string }) {
  return <Vazio titulo={`Nenhum carro com ${busca} nesta aba`} texto="Confira a placa ou veja as outras abas." />
}

function Fila({ ordem, busca }: { ordem: ItemDaOrdem[]; busca: string }) {
  if (ordem.length === 0) {
    return busca ? (
      <SemResultado busca={busca} />
    ) : (
      <Vazio titulo="Ninguém na fila" texto="Quando um cliente chegar, toque em Chegou na Agenda do dia." />
    )
  }
  return (
    <ol className="space-y-3" aria-label="Fila na ordem de atendimento">
      {ordem.map(({ posicao, motivo, atendimento: a, previsto }) => (
        <Item
          key={a.id}
          inicio={
            <span className="numeros text-3xl font-bold">
              <span className="sr-only">Posição </span>
              {ordinal(posicao)}
            </span>
          }
        >
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-lg font-semibold">{a.nome_cliente}</p>
            <Selos atendimento={a} />
          </div>
          <DadosDoCarro atendimento={a} />
          <p className="text-sm text-muted-foreground">
            <ItensComPonto
              itens={[
                <span key="motivo" className="font-medium text-foreground">
                  {MOTIVO_DA_FILA[motivo]}
                </span>,
                a.chegada_em && (
                  <span key="chegada" className="whitespace-nowrap">
                    chegou às <span className="numeros">{horaEmRecife(a.chegada_em)}</span>
                  </span>
                ),
              ]}
            />
          </p>
          <Termino previsto={previsto} atrasado={false} className="text-sm" />
        </Item>
      ))}
    </ol>
  )
}

function CancelarLavagem({
  atendimento,
  aoConfirmar,
  enviando,
  descritor,
}: {
  atendimento: Atendimento
  aoConfirmar: (fechar: () => void) => void
  enviando: boolean
  descritor: string
}) {
  const [aberto, setAberto] = useState(false)
  return (
    <AlertDialog open={aberto} onOpenChange={setAberto}>
      <AlertDialogTrigger asChild>
        <Button variant="ghost" className="text-muted-foreground" aria-describedby={descritor}>
          <X aria-hidden="true" className="size-5" />
          Cancelar lavagem
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent className="data-[size=default]:max-w-[calc(100%-2rem)] data-[size=default]:sm:max-w-md">
        <AlertDialogHeader className="place-items-start text-left">
          <AlertDialogTitle className="text-xl leading-snug font-bold">
            Cancelar a lavagem de {atendimento.nome_cliente}?
          </AlertDialogTitle>
          <AlertDialogDescription className="text-base">
            {atendimento.modelo}, placa <span className="numeros font-semibold text-foreground">{atendimento.placa}</span>
            . A vaga fica livre e o atendimento é encerrado. Isso não pode ser desfeito.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter className="flex-col">
          <AlertDialogCancel size="lg">Voltar</AlertDialogCancel>
          <Button
            variant="destructive"
            size="lg"
            aria-disabled={enviando || undefined}
            aria-busy={enviando || undefined}
            onClick={() => aoConfirmar(() => setAberto(false))}
          >
            {enviando ? 'Salvando…' : 'Cancelar lavagem'}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

/**
 * Previsão de término (seção 8), igual na Fila, em Em lavagem e no Próximo da fila: "Termina ~14:35"
 * com o relógio (o leitor de tela ouve "Termina por volta das 14:35"), ou o selo "Passou do tempo".
 */
function Termino({ previsto, atrasado, className }: Previsto & { className?: string }) {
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

function EmLavagem({
  itens,
  vagas,
  busca,
  modo,
}: {
  itens: CarroLavando[]
  vagas: number
  busca: string
  modo: ModoDoWhatsApp
}) {
  const id = useId()
  const agora = useAgoraPorMinuto()
  const mudar = useMudarStatus()
  const lista = useRef<HTMLUListElement>(null)
  const [emAndamento, setEmAndamento] = useState<number | null>(null)

  /** concluido → em_lavagem. Pela promessa: o toast pode ser tocado depois de trocar de aba. */
  function desfazerConclusao(a: Atendimento) {
    mudar.mutateAsync({ id: a.id, status: 'em_lavagem', statusAtual: 'concluido' }).then(
      () => toast(`Conclusão desfeita — ${a.nome_cliente} voltou para Em lavagem`),
      (erro: unknown) => toast.error(mensagemAmigavel(erro)),
    )
  }

  function acao(a: Atendimento, status: 'concluido' | 'cancelado', depois?: () => void) {
    if (mudar.isPending) return
    setEmAndamento(a.id)
    mudar
      .mutateAsync({ id: a.id, status, statusAtual: 'em_lavagem' })
      .then(
        () => {
          if (status === 'concluido') {
            // No PR do tempo real o "Concluir" avisa o cliente: o engano precisa ter volta na hora
            // (10 s aqui; a API aceita até 2 min).
            toast(`Pronto — ${a.nome_cliente} (${a.placa})`, {
              duration: 10_000,
              action: { label: 'Desfazer', onClick: () => desfazerConclusao(a) },
            })
          } else {
            toast(`Lavagem de ${a.nome_cliente} cancelada`)
          }
        },
        (erro: unknown) => toast.error(mensagemAmigavel(erro)),
      )
      .finally(() => {
        depois?.()
        setEmAndamento(null)
        focarProximo(lista.current, 'concluir', a.id)
      })
  }

  if (itens.length === 0) {
    return busca ? (
      <SemResultado busca={busca} />
    ) : (
      <Vazio
        titulo={`Nenhum carro lavando (0 de ${vagas} vagas)`}
        texto="Toque em Iniciar lavagem para chamar o próximo da fila."
      />
    )
  }
  return (
    <ul ref={lista} tabIndex={-1} className="grid gap-3 focus:outline-none md:grid-cols-2" aria-label="Carros em lavagem">
      {itens.map((a) => {
        const descritor = `${id}-${a.id}`
        const enviando = emAndamento === a.id
        return (
          <li key={a.id} className="flex flex-col gap-4 rounded-xl border bg-card p-4 shadow-xs">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p id={descritor} className="numeros text-2xl font-bold tracking-wide">
                  {a.placa}
                  <span className="sr-only">, {a.nome_cliente}</span>
                </p>
                {a.iniciado_em && (
                  <p
                    className={cn(
                      'inline-flex items-center gap-1.5 font-medium',
                      a.atrasado ? 'text-warning' : 'text-primary',
                    )}
                  >
                    <Timer aria-hidden="true" className="size-4" />
                    Lavando {haQuantoTempo(minutosDesde(a.iniciado_em, agora))}
                  </p>
                )}
              </div>
              <Termino previsto={a.previsto} atrasado={a.atrasado} />
              <p className="text-muted-foreground">
                <ItensComPonto
                  itens={[
                    a.modelo,
                    a.servico_nome,
                    <span key="cliente" className="text-foreground">
                      {a.nome_cliente}
                    </span>,
                  ]}
                />
              </p>
            </div>
            <AvisoDoWhatsApp atendimento={a} aviso={a.whatsapp} modo={modo} descritor={descritor} />
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <Button
                size="lg"
                className="h-14 text-lg sm:flex-1"
                data-acao="concluir"
                data-atendimento={a.id}
                aria-describedby={descritor}
                aria-disabled={enviando || undefined}
                aria-busy={enviando || undefined}
                onClick={() => acao(a, 'concluido')}
              >
                <Check aria-hidden="true" className="size-5" />
                {enviando ? 'Salvando…' : 'Concluir'}
              </Button>
              <CancelarLavagem
                atendimento={a}
                enviando={enviando}
                descritor={descritor}
                aoConfirmar={(fechar) => acao(a, 'cancelado', fechar)}
              />
            </div>
          </li>
        )
      })}
    </ul>
  )
}

const ICONE_DA_FORMA: Record<FormaPagamento, typeof QrCode> = {
  pix: QrCode,
  dinheiro: Banknote,
  // Débito sai da conta do banco; crédito é o cartão: ícones diferentes, não só o nome.
  debito: Landmark,
  credito: CreditCard,
}

/** Link do WhatsApp com o agradecimento já escrito (só com celular e consentimento, seção 5.1). */
function linkDoWhatsApp(atendimento: Atendimento, texto: string): string | null {
  if (!atendimento.celular || !atendimento.whatsapp_consentimento) return null
  return `https://wa.me/${atendimento.celular.replace(/\D/g, '')}?text=${encodeURIComponent(texto)}`
}

const NOME_DA_FORMA = Object.fromEntries(FORMAS_DE_PAGAMENTO.map((f) => [f.valor, f.nome])) as Record<
  FormaPagamento,
  string
>

/**
 * "Copiar mensagem" do balcão (D10: sem chat, o operador manda o agradecimento por conta própria).
 * Se o navegador não deixar copiar, a mensagem fica num campo já selecionado.
 */
function CopiarMensagem({
  texto,
  autoFocus = false,
  secundario = false,
}: {
  texto: string
  autoFocus?: boolean
  /** Com o "Abrir no WhatsApp" na tela, copiar vira a ação secundária. */
  secundario?: boolean
}) {
  const id = useId()
  const [manual, setManual] = useState(false)
  const [copiada, setCopiada] = useState(false)
  const campo = useRef<HTMLTextAreaElement>(null)
  const botao = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (autoFocus) botao.current?.focus()
  }, [autoFocus])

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
      await Promise.race([
        navigator.clipboard.writeText(texto),
        new Promise((_, falhar) => setTimeout(() => falhar(new Error('a cópia não respondeu')), 2000)),
      ])
      // Sem toast: o botão confirma, e um aviso novo empurraria o da entrega (o que tem Desfazer).
      setCopiada(true)
    } catch {
      setManual(true)
    }
  }

  if (manual) {
    return (
      <div className="space-y-1.5">
        <label htmlFor={`${id}-texto`} className="text-sm font-semibold">
          Mensagem de agradecimento
        </label>
        <textarea
          id={`${id}-texto`}
          ref={campo}
          readOnly
          rows={9}
          value={texto}
          onFocus={(e) => e.currentTarget.select()}
          aria-describedby={`${id}-dica`}
          className="w-full rounded-lg border border-input bg-background px-3 py-2 text-base focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        />
        <p id={`${id}-dica`} className="text-sm text-muted-foreground">
          O navegador não deixou copiar. O texto está selecionado: copie pelo menu do aparelho.
        </p>
      </div>
    )
  }
  return (
    <>
      <Button
        ref={botao}
        type="button"
        size="lg"
        variant={secundario ? 'outline' : 'default'}
        className={cn('w-full', !secundario && 'h-14 text-lg')}
        onClick={() => void copiar()}
      >
        {copiada ? <Check aria-hidden="true" className="size-5" /> : <Copy aria-hidden="true" className="size-5" />}
        {copiada ? 'Mensagem copiada' : 'Copiar mensagem'}
      </Button>
      {/* O texto do botão muda, mas isso não é anunciado: a região avisa o leitor de tela. */}
      <span role="status" className="sr-only">
        {copiada ? 'Mensagem copiada' : ''}
      </span>
    </>
  )
}

/**
 * Dialog de entrega: o valor em destaque, a forma de pagamento (obrigatória, quatro cartões grandes)
 * e "Confirmar entrega". No balcão, depois de entregar, mostra o agradecimento para copiar.
 * Fica no nível da lista (não do cartão): o cartão some quando o carro é entregue, o Dialog não.
 */
function DialogDeEntrega({
  pronto,
  balcao,
  aoFechar,
  aoEntregar,
  aoDesfazer,
}: {
  pronto: ProntoParaEntrega | null
  /** O agradecimento do balcão, depois de entregar (null antes). */
  balcao: { atendimento: Atendimento; texto: string } | null
  aoFechar: () => void
  aoEntregar: (pronto: ProntoParaEntrega, forma: FormaPagamento) => Promise<void>
  aoDesfazer: (atendimento: Atendimento) => void
}) {
  const id = useId()
  const [forma, setForma] = useState<FormaPagamento | null>(null)
  const [erro, setErro] = useState<string | null>(null)
  const [enviando, setEnviando] = useState(false)
  const [erroDoEnvio, setErroDoEnvio] = useState<string | null>(null)
  const aberto = pronto !== null || balcao !== null
  const wa = balcao ? linkDoWhatsApp(balcao.atendimento, balcao.texto) : null
  const linkWa = useRef<HTMLAnchorElement>(null)
  useEffect(() => {
    if (wa) linkWa.current?.focus()
  }, [wa])

  // Cada carro começa sem forma escolhida: a escolha é sempre consciente.
  const [deQuem, setDeQuem] = useState<number | null>(null)
  if (pronto && pronto.id !== deQuem) {
    setDeQuem(pronto.id)
    setForma(null)
    setErro(null)
    setErroDoEnvio(null)
  }

  function confirmar(evento: FormEvent) {
    evento.preventDefault()
    if (!pronto || enviando) return
    if (forma === null) {
      setErro('Escolha a forma de pagamento')
      document.getElementById(`${id}-forma-primeiro`)?.focus()
      return
    }
    setEnviando(true)
    setErroDoEnvio(null)
    aoEntregar(pronto, forma)
      .catch((e: unknown) => setErroDoEnvio(mensagemAmigavel(e)))
      .finally(() => setEnviando(false))
  }

  return (
    <Dialog open={aberto} onOpenChange={(valor) => !valor && !enviando && aoFechar()}>
      <DialogContent
        className="max-h-[calc(100dvh-2rem)] overflow-y-auto p-5 sm:max-w-lg sm:p-6"
        onCloseAutoFocus={(e) => e.preventDefault()}
      >
        {balcao ? (
          <>
            <DialogHeader>
              <DialogTitle className="pr-10 text-xl leading-snug font-bold">
                Entregue — <span className="numeros">{balcao.atendimento.placa}</span>
              </DialogTitle>
              <DialogDescription className="text-base">
                Cliente de balcão: mande o agradecimento para {balcao.atendimento.nome_cliente} pelo WhatsApp.
              </DialogDescription>
            </DialogHeader>
            <p className="rounded-lg bg-muted px-4 py-3 break-words whitespace-pre-line">{balcao.texto}</p>
            <div className="flex flex-col gap-2">
              {/* O formulário (e o botão focado) sumiu: o foco vai para a próxima ação. Com celular e
                  consentimento, a principal é abrir a conversa já com o texto; senão, copiar. */}
              {wa && (
                <Button asChild size="lg" className="h-14 w-full text-lg">
                  <a ref={linkWa} href={wa} target="_blank" rel="noopener noreferrer">
                    <MessageCircle aria-hidden="true" className="size-5" />
                    Abrir no WhatsApp{' '}
                    <span className="sr-only">(abre em outra aba)</span>
                  </a>
                </Button>
              )}
              <CopiarMensagem texto={balcao.texto} autoFocus={!wa} secundario={Boolean(wa)} />
              <DialogClose asChild>
                <Button type="button" variant="outline" size="lg" className="w-full">
                  Voltar para Prontos
                </Button>
              </DialogClose>
              <Button
                type="button"
                variant="ghost"
                size="lg"
                className="w-full"
                onClick={() => aoDesfazer(balcao.atendimento)}
              >
                <Undo2 aria-hidden="true" className="size-5" />
                Desfazer entrega
              </Button>
            </div>
          </>
        ) : pronto ? (
          <form noValidate onSubmit={confirmar} className="space-y-5">
            <DialogHeader>
              {/* A folga do X fica só no título: o bloco do valor ocupa a largura da grade abaixo. */}
              <DialogTitle className="pr-10 text-xl leading-snug font-bold">
                Entregar <span className="numeros">{pronto.placa}</span>
              </DialogTitle>
              {/* O valor faz parte da descrição: o leitor de tela ouve quanto cobrar ao abrir. */}
              <DialogDescription asChild>
                <div className="space-y-4 text-base">
                  <p>
                    <ItensComPonto itens={[pronto.nome_cliente, pronto.modelo, pronto.servico_nome]} />
                  </p>
                  <p className="rounded-xl bg-accent px-4 py-3 text-foreground">
                    <span className="block text-sm font-medium text-accent-foreground">Valor a cobrar</span>{' '}
                    <span className="numeros block text-4xl font-bold tracking-tight">
                      {formatarPreco(pronto.valor_a_cobrar_centavos)}
                    </span>
                  </p>
                </div>
              </DialogDescription>
            </DialogHeader>
            <GrupoDeOpcoes
              id={`${id}-forma`}
              nome={`${id}-forma`}
              legenda="Forma de pagamento (obrigatória)"
              valor={forma}
              aoMudar={(v) => {
                setForma(v as FormaPagamento)
                setErro(null)
              }}
              erro={erro}
              className="grid-cols-2"
              classeDaOpcao="min-h-16 items-center justify-center gap-2 text-lg font-semibold"
              opcoes={FORMAS_DE_PAGAMENTO.map((f) => {
                const Icone = ICONE_DA_FORMA[f.valor]
                return {
                  valor: f.valor,
                  conteudo: (
                    <>
                      <Icone aria-hidden="true" className="size-5 shrink-0" />
                      {f.nome}
                    </>
                  ),
                }
              })}
            />
            <div className="space-y-3">
              <ErroDoEnvio mensagem={erroDoEnvio} />
              <BotaoEnviar
                enviando={enviando}
                // A última olhada antes de avisar o cliente confirma a escolha.
                texto={forma ? `Confirmar entrega · ${NOME_DA_FORMA[forma]}` : 'Confirmar entrega'}
                textoEnviando="Entregando…"
                aoPressionar={() => {}}
              />
              <DialogClose asChild>
                <Button type="button" variant="ghost" size="lg" className="w-full">
                  Voltar
                </Button>
              </DialogClose>
            </div>
          </form>
        ) : null}
      </DialogContent>
    </Dialog>
  )
}

function Prontos({ itens, busca, modo }: { itens: ProntoParaEntrega[]; busca: string; modo: ModoDoWhatsApp }) {
  const id = useId()
  const agora = useAgoraPorMinuto()
  const mudar = useMudarStatus()
  const entregar = useEntregar()
  const lista = useRef<HTMLUListElement>(null)
  const [aberto, setAberto] = useState<ProntoParaEntrega | null>(null)
  const [balcao, setBalcao] = useState<{ atendimento: Atendimento; texto: string } | null>(null)
  // O botão que abriu o Dialog: o foco volta para ele (ou para o próximo "Entregar", se ele sumiu).
  const gatilho = useRef<number | null>(null)

  function fechar() {
    setAberto(null)
    setBalcao(null)
    const feito = gatilho.current
    requestAnimationFrame(() => {
      const mesmo = lista.current?.querySelector<HTMLElement>(`[data-acao="entregar"][data-atendimento="${feito}"]`)
      if (mesmo) mesmo.focus()
      else if (feito !== null) focarProximo(lista.current, 'entregar', feito)
    })
  }

  /** entregue → concluido. Pela promessa: o toast pode ser tocado depois de trocar de aba. */
  function desfazer(a: Atendimento, depois?: () => void) {
    mudar.mutateAsync({ id: a.id, status: 'concluido', statusAtual: 'entregue' }).then(
      () => {
        toast(`Entrega desfeita — ${a.nome_cliente} voltou para Prontos`)
        depois?.()
      },
      (erro: unknown) => toast.error(mensagemAmigavel(erro)),
    )
  }

  async function confirmar(pronto: ProntoParaEntrega, forma: FormaPagamento) {
    const entregue = await entregar.mutateAsync({ id: pronto.id, forma })
    // A entrega avisa o cliente: o engano precisa ter volta na hora (10 s aqui; a API aceita 2 min).
    toast(`Entregue — ${pronto.nome_cliente} (${pronto.placa}) · ${NOME_DA_FORMA[forma]}`, {
      duration: 10_000,
      action: { label: 'Desfazer', onClick: () => desfazer(entregue) },
    })
    if (entregue.mensagem_entrega) {
      setBalcao({ atendimento: entregue, texto: entregue.mensagem_entrega })
      setAberto(null)
    } else {
      fechar()
    }
  }

  const dialogo = (
    <DialogDeEntrega
      pronto={aberto}
      balcao={balcao}
      aoFechar={fechar}
      aoEntregar={confirmar}
      aoDesfazer={(a) => desfazer(a, fechar)}
    />
  )

  if (itens.length === 0) {
    return (
      <>
        {busca ? (
          <SemResultado busca={busca} />
        ) : (
          <Vazio titulo="Nenhum carro esperando retirada" texto="Os carros aparecem aqui depois de Concluir." />
        )}
        {dialogo}
      </>
    )
  }
  return (
    <>
      <ul ref={lista} tabIndex={-1} className="grid gap-3 focus:outline-none md:grid-cols-2" aria-label="Carros prontos">
        {/* O que espera há mais tempo vem primeiro: o carro esquecido de ontem não fica no fim. */}
        {[...itens].sort((x, y) => (x.concluido_em ?? '').localeCompare(y.concluido_em ?? '')).map((a) => {
          const descritor = `${id}-${a.id}`
          const antigo = a.concluido_em ? prontoDesde(a.concluido_em, agora) : null
          return (
            <li key={a.id} className="flex flex-col gap-4 rounded-xl border bg-card p-4 shadow-xs">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p id={descritor} className="flex flex-wrap items-center gap-2">
                    <span className="numeros text-2xl font-bold tracking-wide">{a.placa}</span>
                    <span className="sr-only">, {a.nome_cliente}</span>
                    {/* Avisa antes de entregar que este não tem o chat: vai precisar mandar a mensagem. */}
                    {a.origem === 'balcao' && <Badge variant="outline">Balcão</Badge>}
                  </p>
                  {antigo ? (
                    <Badge variant="alerta">
                      <CalendarClock aria-hidden="true" />
                      {antigo}
                    </Badge>
                  ) : (
                    a.concluido_em && (
                      <p className="inline-flex items-center gap-1.5 font-medium text-success">
                        <CircleCheck aria-hidden="true" className="size-4" />
                        Pronto {haQuantoTempo(minutosDesde(a.concluido_em, agora))}
                      </p>
                    )
                  )}
                </div>
                <p className="text-muted-foreground">
                  <ItensComPonto
                    itens={[
                      a.modelo,
                      a.servico_nome,
                      <span key="cliente" className="text-foreground">
                        {a.nome_cliente}
                      </span>,
                    ]}
                  />
                </p>
              </div>
              <AvisoDoWhatsApp atendimento={a} aviso={a.whatsapp} modo={modo} descritor={descritor} />
              <div className="border-t pt-3">
                <p className="text-sm text-muted-foreground">Valor a cobrar</p>
                <p className="numeros text-2xl font-bold tracking-tight">{formatarPreco(a.valor_a_cobrar_centavos)}</p>
              </div>
              <Button
                size="lg"
                className="h-14 text-lg"
                data-acao="entregar"
                data-atendimento={a.id}
                aria-describedby={descritor}
                aria-haspopup="dialog"
                aria-expanded={aberto?.id === a.id}
                onClick={(evento) => {
                  // Sem DialogTrigger, o botão manteria o foco enquanto o Dialog esconde o resto
                  // da página (aria-hidden). O foco volta para ele ao fechar (`fechar`).
                  evento.currentTarget.blur()
                  gatilho.current = a.id
                  setBalcao(null)
                  setAberto(a)
                }}
              >
                <HandCoins aria-hidden="true" className="size-5" />
                Entregar
              </Button>
            </li>
          )
        })}
      </ul>
      {dialogo}
    </>
  )
}

// --- Cliente no balcão -----------------------------------------------------------------------

type CampoBalcao = 'nome' | 'placa' | 'modelo' | 'servico' | 'celular'
const ORDEM_BALCAO: readonly CampoBalcao[] = ['nome', 'placa', 'modelo', 'servico', 'celular']
const VAZIO = { nome: '', placa: '', modelo: '', celular: '' }

function FormBalcao({ aoTerminar }: { aoTerminar: (nome: string) => void }) {
  const id = useId()
  const servicos = useServicos()
  const cadastrar = useCadastrarBalcao()
  const [valores, setValores] = useState(VAZIO)
  const [servico, setServico] = useState<number | null>(null)
  const [consentimento, setConsentimento] = useState(false)
  const [erros, setErros] = useState<Erros<CampoBalcao>>({})
  const pressionouEnviar = useRef(false)

  function validarCampo(campo: CampoBalcao, v = valores, marcado = consentimento): string | null {
    switch (campo) {
      case 'nome':
        return validarNome(v.nome)
      case 'placa':
        return validarPlaca(v.placa)
      case 'modelo':
        return validarModelo(v.modelo)
      case 'servico':
        return servico === null ? 'Escolha o tipo de lavagem' : null
      case 'celular':
        if (!v.celular) return marcado ? 'Informe o celular para enviar os avisos' : null
        return validarCelular(v.celular)
    }
  }

  function mudar(campo: keyof typeof VAZIO, valor: string) {
    const novos = { ...valores, [campo]: valor }
    setValores(novos)
    if (erros[campo]) setErros((x) => ({ ...x, [campo]: validarCampo(campo, novos) }))
  }

  function aoSair(campo: keyof typeof VAZIO) {
    if (pressionouEnviar.current || !valores[campo]) return
    setErros((x) => ({ ...x, [campo]: validarCampo(campo) }))
  }

  function idDoCampo(campo: CampoBalcao) {
    return campo === 'servico' ? `${id}-servico-primeiro` : `${id}-${campo}`
  }

  function enviar(evento: FormEvent) {
    evento.preventDefault()
    pressionouEnviar.current = false
    if (cadastrar.isPending) return
    const novos = Object.fromEntries(ORDEM_BALCAO.map((c) => [c, validarCampo(c)])) as Erros<CampoBalcao>
    setErros(novos)
    const primeiro = ORDEM_BALCAO.find((c) => novos[c])
    if (primeiro) {
      document.getElementById(idDoCampo(primeiro))?.focus()
      return
    }
    if (servico === null) return
    const nome = valores.nome.trim()
    cadastrar.mutate(
      {
        nome,
        placa: valores.placa,
        modelo: valores.modelo.trim(),
        servico_id: servico,
        ...(valores.celular ? { celular: digitosDoCelular(valores.celular) } : {}),
        consentimento_whatsapp: consentimento,
      },
      {
        onSuccess: () => aoTerminar(nome),
        onError: (erro) => {
          const doServidor = errosDeCampo(erro) as Erros<CampoBalcao>
          if (Object.keys(doServidor).length) {
            setErros((x) => ({ ...x, ...doServidor }))
            focarPrimeiroErro(id, ['nome', 'placa', 'modelo', 'celular'] as const, doServidor)
          }
        },
      },
    )
  }

  const erroGeral =
    cadastrar.isError && Object.keys(errosDeCampo(cadastrar.error)).length === 0
      ? mensagemAmigavel(cadastrar.error)
      : null

  return (
    <form noValidate onSubmit={enviar} className="space-y-5">
      <Campo
        id={`${id}-nome`}
        rotulo="Nome"
        autoComplete="off"
        autoCapitalize="words"
        enterKeyHint="next"
        value={valores.nome}
        onChange={(e) => mudar('nome', e.target.value)}
        onBlur={() => aoSair('nome')}
        erro={erros.nome}
      />
      <div className="grid gap-5 sm:grid-cols-2">
        <Campo
          id={`${id}-placa`}
          rotulo="Placa"
          inputMode="text"
          autoComplete="off"
          autoCapitalize="characters"
          autoCorrect="off"
          spellCheck={false}
          enterKeyHint="next"
          maxLength={7}
          dica="ABC1D23 ou ABC1234"
          className="numeros uppercase"
          value={valores.placa}
          onChange={(e) => mudar('placa', mascararPlaca(e.target.value))}
          onBlur={() => aoSair('placa')}
          erro={erros.placa}
        />
        <Campo
          id={`${id}-modelo`}
          rotulo="Modelo"
          autoComplete="off"
          autoCapitalize="words"
          enterKeyHint="next"
          value={valores.modelo}
          onChange={(e) => mudar('modelo', e.target.value)}
          onBlur={() => aoSair('modelo')}
          erro={erros.modelo}
        />
      </div>
      {servicos.isPending ? (
        <Esqueleto className="h-36" />
      ) : servicos.isError ? (
        <ErroAoCarregar mensagem={mensagemAmigavel(servicos.error)} aoTentarDeNovo={() => void servicos.refetch()} />
      ) : (
        <CartoesDeServico
          id={`${id}-servico`}
          compacto
          mostrarPreco={false}
          servicos={servicos.data}
          valor={servico}
          aoMudar={(v) => {
            setServico(v)
            setErros((x) => ({ ...x, servico: null }))
          }}
          erro={erros.servico}
        />
      )}
      <Campo
        id={`${id}-celular`}
        rotulo="Celular (opcional)"
        obrigatorio={false}
        type="tel"
        inputMode="tel"
        autoComplete="off"
        enterKeyHint="done"
        dica="Para avisar quando o carro ficar pronto. Exemplo: (81) 99999-9999"
        value={valores.celular}
        onChange={(e) => mudar('celular', mascararCelular(e.target.value))}
        onBlur={() => aoSair('celular')}
        erro={erros.celular}
      />
      <CaixaDeMarcar
        id={`${id}-whatsapp`}
        rotulo="Cliente autorizou receber avisos pelo WhatsApp"
        marcado={consentimento}
        aoMudar={(marcado) => {
          setConsentimento(marcado)
          if (erros.celular) setErros((x) => ({ ...x, celular: validarCampo('celular', valores, marcado) }))
        }}
        dica="Marque só se o cliente disser que sim."
      />
      <div className="space-y-3">
        <ErroDoEnvio mensagem={erroGeral} />
        <BotaoEnviar
          enviando={cadastrar.isPending}
          texto="Colocar na fila"
          textoEnviando="Salvando…"
          aoPressionar={() => (pressionouEnviar.current = true)}
        />
        <DialogClose asChild>
          <Button type="button" variant="ghost" size="lg" className="w-full">
            Cancelar
          </Button>
        </DialogClose>
      </div>
    </form>
  )
}

function ClienteNoBalcao({ aoCadastrar }: { aoCadastrar: () => void }) {
  const [aberto, setAberto] = useState(false)
  return (
    <Dialog open={aberto} onOpenChange={setAberto}>
      <DialogTrigger asChild>
        <Button variant="outline" size="lg">
          <Plus aria-hidden="true" className="size-5" />
          Cliente no balcão
        </Button>
      </DialogTrigger>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto p-5 sm:max-w-lg sm:p-6">
        <DialogHeader className="pr-10">
          <DialogTitle className="text-xl leading-snug font-bold">Cliente no balcão</DialogTitle>
          <DialogDescription className="text-base">
            Para quem chegou sem agendar. Ele entra direto na fila.
          </DialogDescription>
        </DialogHeader>
        <FormBalcao
          aoTerminar={(nome) => {
            setAberto(false)
            toast(`${nome} entrou na fila`)
            aoCadastrar()
          }}
        />
      </DialogContent>
    </Dialog>
  )
}

const NOME_DA_ABA: Record<Aba, string> = {
  agenda: 'Agenda do dia',
  fila: 'Fila',
  lavagem: 'Em lavagem',
  prontos: 'Prontos',
}

/** Busca por placa: filtra todas as abas enquanto digita e diz em quais o carro aparece. */
function BuscaPlaca({
  valor,
  aoMudar,
  encontrados,
  aoIrPara,
}: {
  valor: string
  aoMudar: (v: string) => void
  encontrados: Aba[] | null
  aoIrPara: (aba: Aba) => void
}) {
  const id = useId()
  return (
    <div className="space-y-2">
      <Label htmlFor={`${id}-placa`} className="text-base font-semibold">
        Buscar placa
      </Label>
      <div className="relative">
        <Search
          aria-hidden="true"
          className="pointer-events-none absolute top-1/2 left-3 size-5 -translate-y-1/2 text-muted-foreground"
        />
        <Input
          id={`${id}-placa`}
          type="search"
          inputMode="text"
          autoComplete="off"
          autoCapitalize="characters"
          autoCorrect="off"
          spellCheck={false}
          enterKeyHint="search"
          maxLength={10}
          // O "x" nativo do type=search não existe em todo navegador: o botão Limpar abaixo o substitui.
          className="numeros pr-12 pl-10 uppercase [&::-webkit-search-cancel-button]:appearance-none"
          aria-describedby={`${id}-resultado`}
          value={valor}
          onChange={(e) => aoMudar(e.target.value)}
        />
        {valor && (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label="Limpar busca"
            className="absolute top-0 right-0 text-muted-foreground"
            onClick={() => {
              aoMudar('')
              document.getElementById(`${id}-placa`)?.focus()
            }}
          >
            <X aria-hidden="true" className="size-5" />
          </Button>
        )}
      </div>
      <div id={`${id}-resultado`} aria-live="polite" className="min-h-6 text-sm">
        {encontrados === null ? (
          <span className="text-muted-foreground">Parte da placa já basta, como 1D23.</span>
        ) : encontrados.length === 0 ? (
          <span className="font-medium">Nenhum carro de hoje com essa placa.</span>
        ) : (
          <span className="flex flex-wrap items-center gap-x-2">
            <span className="font-medium">Encontrado em:</span>
            {encontrados.map((aba) => (
              <Button key={aba} type="button" variant="link" className="h-11 px-2 text-sm" onClick={() => aoIrPara(aba)}>
                {NOME_DA_ABA[aba]}
              </Button>
            ))}
          </span>
        )}
      </div>
    </div>
  )
}

/** Número da aba. Os espaços ficam fora dos spans: sem eles o leitor de tela lê "Fila4na fila". */
function Contador({ children, rotulo }: { children: ReactNode; rotulo: string }) {
  return (
    <>
      {' '}
      <Badge variant="outline" className="numeros bg-card">
        {children}
        {' '}
        <span className="sr-only">{rotulo}</span>
      </Badge>
    </>
  )
}

/**
 * /operador (operador e admin): o "Próximo da fila" com Iniciar lavagem sempre no topo, a busca
 * por placa e as abas Agenda do dia, Fila, Em lavagem e Prontos. Ao vivo pelo SSE (seção 11): outro
 * operador agiu, a tela muda sozinha; fora do ar, busca de novo a cada 30 s e depois de cada ação.
 */
export function Operador() {
  useTituloDaPagina('Operação')
  useTempoReal()
  const hoje = hojeEmRecife()
  const doDia = useAtendimentosDoDia(hoje)
  const fila = useFilaDaEquipe()
  // A aba inicial depende de haver alguém para chegar: decidida uma vez, quando a agenda chega.
  const [escolhida, setAba] = useState<Aba | null>(null)
  const [busca, setBusca] = useState('')
  const trecho = trechoDePlaca(busca)
  const combina = (a: Atendimento) => !trecho || a.placa.includes(trecho)

  const agenda = (doDia.data ?? []).filter(combina)
  const naAgendaFiltrada = agenda.some((a) => a.origem === 'app' && a.horario_agendado)
  const ordem = (fila.data?.ordem ?? []).filter((i) => combina(i.atendimento))
  const lavando = (fila.data?.em_lavagem ?? []).filter(combina)
  // Carros que passaram do tempo, contados em todas as vagas (não só nos da busca).
  const atrasados = (fila.data?.em_lavagem ?? []).filter((a) => a.atrasado).length
  const prontos = (fila.data?.concluidos ?? []).filter(combina)
  const naAgenda = (doDia.data ?? []).filter((a) => a.origem === 'app' && a.status === 'agendado').length
  if (escolhida === null && doDia.data) setAba(naAgenda === 0 ? 'fila' : 'agenda')
  const aba: Aba = escolhida ?? 'agenda'
  /** Em quais abas aparece uma placa (a mesma conta da tela, para a troca automática). */
  function abasCom(t: string): Aba[] {
    const tem = (a: Atendimento) => a.placa.includes(t)
    return (
      [
        ['agenda', (doDia.data ?? []).some((a) => tem(a) && a.origem === 'app' && a.horario_agendado)],
        ['fila', (fila.data?.ordem ?? []).some((i) => tem(i.atendimento))],
        ['lavagem', (fila.data?.em_lavagem ?? []).some(tem)],
        ['prontos', (fila.data?.concluidos ?? []).some(tem)],
      ] as const
    )
      .filter(([, achou]) => achou)
      .map(([nome]) => nome)
  }
  const encontrados: Aba[] | null = trecho ? abasCom(trecho) : null

  /** Busca enquanto digita: se a aba aberta não tem o carro, vai para a primeira que tem. */
  function buscar(valor: string) {
    setBusca(valor)
    const t = trechoDePlaca(valor)
    if (!t) return
    const achou = abasCom(t)
    const primeira = achou[0]
    if (primeira && !achou.includes(aba)) setAba(primeira)
  }
  const buscaVisivel = trecho ? busca.trim().toUpperCase() : ''

  function conteudo(
    consulta: { isPending: boolean; isError: boolean; isFetching: boolean; error: unknown; refetch: () => unknown },
    rotulo: string,
    lista: () => ReactNode,
  ) {
    if (consulta.isPending) {
      return (
        <Carregando rotulo={`Carregando ${rotulo}…`}>
          {Array.from({ length: 3 }, (_, i) => (
            <Esqueleto key={i} className="h-24" />
          ))}
        </Carregando>
      )
    }
    if (consulta.isError) {
      return (
        <ErroAoCarregar
          mensagem={`Não deu para carregar ${rotulo}. ${mensagemAmigavel(consulta.error)}`}
          aoTentarDeNovo={() => void consulta.refetch()}
          tentando={consulta.isFetching}
        />
      )
    }
    return lista()
  }

  return (
    <section aria-labelledby="titulo-pagina" className="space-y-6">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
            <h1 id="titulo-pagina" className="text-2xl font-bold tracking-tight">
              Operação
            </h1>
            <AoVivo />
          </div>
          <p className="mt-1 text-muted-foreground first-letter:uppercase">{diaPorExtenso(hoje)}</p>
        </div>
        <ClienteNoBalcao aoCadastrar={() => setAba('fila')} />
      </header>

      <ProximoDaFila fila={fila} />

      <BuscaPlaca valor={busca} aoMudar={buscar} encontrados={encontrados} aoIrPara={setAba} />

      <Tabs value={aba} onValueChange={(v) => setAba(v as Aba)}>
        <TabsList className="grid h-auto w-full grid-cols-2 sm:grid-cols-4">
          <TabsTrigger value="agenda">
            Agenda do dia
            {doDia.data &&
              (trecho ? (
                <Contador rotulo="com essa placa">{agenda.filter((a) => a.origem === 'app' && a.horario_agendado).length}</Contador>
              ) : (
                <Contador rotulo="para chegar">{naAgenda}</Contador>
              ))}
          </TabsTrigger>
          <TabsTrigger value="fila">
            Fila
            {fila.data && (
              <Contador rotulo={trecho ? 'com essa placa' : 'na fila'}>{trecho ? ordem.length : fila.data.ordem.length}</Contador>
            )}
          </TabsTrigger>
          <TabsTrigger value="lavagem" className="min-w-0 flex-wrap py-1.5 whitespace-normal">
            Em lavagem
            {fila.data &&
              (trecho ? (
                <Contador rotulo="com essa placa">{lavando.length}</Contador>
              ) : (
                <Contador rotulo="vagas ocupadas">
                  {fila.data.em_lavagem.length} de {fila.data.vagas}
                </Contador>
              ))}
            {atrasados > 0 && (
              <>
                <span className="sr-only">;</span>{' '}
                <Badge variant="alerta">
                  <TriangleAlert aria-hidden="true" />
                  {atrasados} passou do tempo
                </Badge>
              </>
            )}
          </TabsTrigger>
          <TabsTrigger value="prontos">
            Prontos
            {fila.data && (
              <Contador
                rotulo={trecho ? 'com essa placa' : fila.data.concluidos.length === 1 ? 'pronto' : 'prontos'}
              >
                {trecho ? prontos.length : fila.data.concluidos.length}
              </Contador>
            )}
          </TabsTrigger>
        </TabsList>
        <TabsContent value="agenda" className="mt-4">
          {conteudo(doDia, 'a agenda', () =>
            trecho && !naAgendaFiltrada ? <SemResultado busca={buscaVisivel} /> : <AgendaDoDia itens={agenda} buscando={Boolean(trecho)} />,
          )}
        </TabsContent>
        <TabsContent value="fila" className="mt-4">
          {conteudo(fila, 'a fila', () => <Fila ordem={ordem} busca={buscaVisivel} />)}
        </TabsContent>
        <TabsContent value="lavagem" className="mt-4">
          {conteudo(fila, 'os carros em lavagem', () => (
            <EmLavagem
              itens={lavando}
              vagas={fila.data?.vagas ?? 0}
              busca={buscaVisivel}
              modo={fila.data?.whatsapp_modo ?? 'console'}
            />
          ))}
        </TabsContent>
        <TabsContent value="prontos" className="mt-4">
          {conteudo(fila, 'os prontos', () => (
            <Prontos itens={prontos} busca={buscaVisivel} modo={fila.data?.whatsapp_modo ?? 'console'} />
          ))}
        </TabsContent>
      </Tabs>
    </section>
  )
}
