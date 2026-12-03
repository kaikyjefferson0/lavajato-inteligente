import {
  CalendarClock,
  CalendarPlus,
  CarFront,
  Check,
  CircleCheck,
  Droplets,
  Hourglass,
  PartyPopper,
  QrCode,
  X,
} from 'lucide-react'
import { useEffect, useId, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { CartoesDeServico, EscolhaDeData, EscolhaDeHorario } from '@/components/agenda/Escolhas'
import { ID_DO_PAGAMENTO, MensagensDoBot } from '@/components/chat/MensagensDoBot'
import { AoVivo } from '@/components/estado/AoVivo'
import { useMensagens, useTempoReal } from '@/lib/tempo-real'
import { Carregando, ErroAoCarregar, Esqueleto } from '@/components/estado/Estados'
import { CaixaDeMarcar } from '@/components/formulario/CaixaDeMarcar'
import { Campo } from '@/components/formulario/Campo'
import { BotaoEnviar, ErroDoEnvio } from '@/components/formulario/Envio'
import { ItensComPonto } from '@/components/texto/ItensComPonto'
import { Button } from '@/components/ui/button'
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
  cercaDe,
  diaPorExtenso,
  ehErroDeHorario,
  formatarPreco,
  hojeEmRecife,
  horaEmRecife,
  mensagemAmigavel,
  ordinal,
  proximosDiasAbertos,
  STATUS_ATIVOS,
  useAgendar,
  useConfiguracoes,
  useMeusAtendimentos,
  useMinhaPosicao,
  useMudarStatus,
  useRemarcar,
  useServicos,
  type Atendimento,
  type Configuracoes,
  type FilaDoCliente,
  type StatusAtendimento,
} from '@/lib/agenda'
import { errosDeCampo, useUsuarioAtual } from '@/lib/auth'
import { focarPrimeiroErro, type Erros } from '@/lib/formulario'
import { useTituloDaPagina } from '@/lib/titulo'
import { cn } from '@/lib/utils'
import { mascararPlaca, validarModelo, validarPlaca } from '@/lib/validacao'

/** Leva o foco ao título da tela depois de uma ação que troca o conteúdo (agendar, cancelar). */
function focarTitulo() {
  requestAnimationFrame(() => {
    const titulo = document.querySelector<HTMLElement>('main h1')
    if (!titulo) return
    titulo.tabIndex = -1
    titulo.focus()
  })
}

function maiuscula(texto: string): string {
  return texto.charAt(0).toUpperCase() + texto.slice(1)
}

function Titulo({ texto, apoio }: { texto: string; apoio?: string }) {
  return (
    <header className="mb-6">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h1 id="titulo-pagina" className="text-2xl font-bold tracking-tight">
          {texto}
        </h1>
        <AoVivo />
      </div>
      {apoio && <p className="mt-1 text-muted-foreground">{apoio}</p>}
    </header>
  )
}

// --- Escolha de dia e horário (agendar e remarcar) ---------------------------------------------

function useDias(config: Configuracoes | undefined) {
  return useMemo(() => {
    const agora = new Date()
    return {
      hoje: hojeEmRecife(agora),
      dias: config ? proximosDiasAbertos(config, agora) : [],
    }
  }, [config])
}

// --- Sem pedido ativo: agendar ---------------------------------------------------------------

type CampoAgendar = 'servico' | 'data' | 'horario' | 'placa' | 'modelo'
const ORDEM: readonly CampoAgendar[] = ['servico', 'data', 'horario', 'placa', 'modelo']

function idDoCampo(id: string, campo: CampoAgendar): string {
  // Os grupos de rádio focam o primeiro rádio do grupo; os campos de texto, o próprio campo.
  return campo === 'placa' || campo === 'modelo' ? `${id}-${campo}` : `${id}-${campo}-primeiro`
}

function Agendar({ ultimo }: { ultimo: Atendimento | undefined }) {
  const id = useId()
  const usuario = useUsuarioAtual().data
  const servicos = useServicos()
  const config = useConfiguracoes()
  const { hoje, dias } = useDias(config.data)
  const agendar = useAgendar()

  const [servico, setServico] = useState<number | null>(null)
  const [dataEscolhida, setData] = useState<string | null>(null)
  const [horario, setHorario] = useState<string | null>(null)
  // Pré-preenchidos com o carro do último atendimento.
  const [placa, setPlaca] = useState(ultimo?.placa ?? '')
  const [modelo, setModelo] = useState(ultimo?.modelo ?? '')
  // Consentimento: sempre ação explícita (5.1). Desmarcado, a menos que a conta já tenha consentido.
  const jaConsentiu = usuario?.whatsapp_consentimento === true
  const [avisar, setAvisar] = useState(false)
  const [erros, setErros] = useState<Erros<CampoAgendar>>({})
  const pressionouEnviar = useRef(false)

  // Sem escolha, o primeiro dia aberto já vem selecionado: os horários aparecem de cara.
  const data = dataEscolhida ?? dias[0] ?? null

  function escolherData(dia: string) {
    setData(dia)
    setHorario(null)
    setErros((x) => ({ ...x, data: null, horario: null }))
  }

  function validar(): Erros<CampoAgendar> {
    return {
      servico: servico === null ? 'Escolha o tipo de lavagem' : null,
      data: data === null ? 'Escolha o dia' : null,
      horario: horario === null ? 'Escolha um horário' : null,
      placa: validarPlaca(placa),
      modelo: validarModelo(modelo),
    }
  }

  function enviar(evento: FormEvent) {
    evento.preventDefault()
    pressionouEnviar.current = false
    if (agendar.isPending) return
    const novos = validar()
    setErros(novos)
    if (ORDEM.some((c) => novos[c])) {
      const primeiro = ORDEM.find((c) => novos[c])
      if (primeiro) document.getElementById(idDoCampo(id, primeiro))?.focus()
      return
    }
    if (servico === null || data === null || horario === null) return
    // mutateAsync (e não os callbacks do mutate): ao dar certo, a lista atualiza e este formulário
    // desmonta antes dos callbacks do mutate rodarem; a promessa resolve mesmo assim.
    agendar.mutateAsync(
      {
        servico_id: servico,
        data,
        horario,
        placa,
        modelo: modelo.trim(),
        avisar_whatsapp: !jaConsentiu && avisar,
      }).then(
        (criado) => {
          toast(`Lavagem agendada para ${diaPorExtenso(criado.data_agendada, hoje)} às ${criado.horario_agendado}`)
          focarTitulo()
        },
        (erro: unknown) => {
          if (ehErroDeHorario(erro)) {
            setHorario(null)
            return
          }
          const doServidor = errosDeCampo(erro) as Erros<CampoAgendar>
          if (Object.keys(doServidor).length) {
            setErros((x) => ({ ...x, ...doServidor }))
            focarPrimeiroErro(id, ['placa', 'modelo'] as const, doServidor)
          }
        },
      )
  }

  if (servicos.isPending || config.isPending) {
    return (
      <Carregando rotulo="Carregando os tipos de lavagem…">
        <div className="grid gap-2 sm:grid-cols-3">
          {Array.from({ length: 3 }, (_, i) => (
            <Esqueleto key={i} className="h-32" />
          ))}
        </div>
        <Esqueleto className="h-12" />
      </Carregando>
    )
  }
  if (servicos.isError || config.isError) {
    return (
      <ErroAoCarregar
        mensagem={mensagemAmigavel(servicos.error ?? config.error)}
        aoTentarDeNovo={() => {
          void servicos.refetch()
          void config.refetch()
        }}
        tentando={servicos.isFetching || config.isFetching}
      />
    )
  }

  const erroGeral =
    agendar.isError && Object.keys(errosDeCampo(agendar.error)).length === 0
      ? mensagemAmigavel(agendar.error)
      : null
  const escolhido = servicos.data.find((s) => s.id === servico)

  return (
    <form noValidate onSubmit={enviar} className="space-y-8">
      <CartoesDeServico
        id={`${id}-servico`}
        servicos={servicos.data}
        valor={servico}
        aoMudar={(v) => {
          setServico(v)
          setErros((x) => ({ ...x, servico: null }))
        }}
        erro={erros.servico}
      />

      {dias.length === 0 ? (
        <p className="rounded-xl border border-dashed bg-card p-4 text-muted-foreground">
          Não há dias abertos para agendar agora. Tente de novo mais tarde.
        </p>
      ) : (
        <EscolhaDeData id={`${id}-data`} dias={dias} hoje={hoje} valor={data} aoMudar={escolherData} erro={erros.data} />
      )}

      <EscolhaDeHorario
        id={`${id}-horario`}
        data={data}
        valor={horario}
        aoMudar={(h) => {
          setHorario(h)
          setErros((x) => ({ ...x, horario: null }))
        }}
        erro={erros.horario}
      />

      <fieldset className="min-w-0 space-y-4">
        <legend className="mb-2 text-base font-semibold">Seu carro</legend>
        <div className="grid gap-4 sm:grid-cols-2">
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
            dica="Exemplo: ABC1D23 ou ABC1234"
            className="numeros uppercase"
            value={placa}
            onChange={(e) => {
              const valor = mascararPlaca(e.target.value)
              setPlaca(valor)
              if (erros.placa) setErros((x) => ({ ...x, placa: validarPlaca(valor) }))
            }}
            onBlur={() => {
              if (!pressionouEnviar.current && placa) setErros((x) => ({ ...x, placa: validarPlaca(placa) }))
            }}
            erro={erros.placa}
          />
          <Campo
            id={`${id}-modelo`}
            rotulo="Modelo"
            autoComplete="off"
            autoCapitalize="words"
            enterKeyHint="done"
            dica="Exemplo: Onix prata"
            value={modelo}
            onChange={(e) => {
              setModelo(e.target.value)
              if (erros.modelo) setErros((x) => ({ ...x, modelo: validarModelo(e.target.value) }))
            }}
            onBlur={() => {
              if (!pressionouEnviar.current && modelo) setErros((x) => ({ ...x, modelo: validarModelo(modelo) }))
            }}
            erro={erros.modelo}
          />
        </div>
      </fieldset>

      <CaixaDeMarcar
        id={`${id}-whatsapp`}
        rotulo="Me avise no WhatsApp quando meu carro ficar pronto"
        marcado={jaConsentiu || avisar}
        aoMudar={setAvisar}
        desabilitado={jaConsentiu}
        dica={
          jaConsentiu ? (
            <>
              Você já recebe avisos pelo WhatsApp. Para parar, acesse{' '}
              <Link to="/perfil" className="font-semibold text-accent-foreground underline underline-offset-4">
                Meu perfil
              </Link>
              .
            </>
          ) : (
            'Só mandamos avisos da sua lavagem. Você pode mudar isso quando quiser no seu perfil.'
          )
        }
      />

      <div className="space-y-3">
        {/* Resumo logo acima do botão: o tipo escolhido lá em cima não precisa ser lembrado. */}
        <p aria-live="polite" className="rounded-lg bg-muted px-3 py-2.5 empty:hidden">
          {escolhido && data && horario && (
            // Cada parte inteira; quando a linha quebra no celular, o "·" não abre a linha nova.
            <ItensComPonto
              itens={[
                <span key="servico" className="font-semibold">
                  {escolhido.nome}
                </span>,
                <span key="quando" className="whitespace-nowrap">
                  {maiuscula(diaPorExtenso(data, hoje))} às <span className="numeros">{horario}</span>
                </span>,
                <span key="preco" className="numeros whitespace-nowrap">
                  {formatarPreco(escolhido.preco_centavos)}
                </span>,
              ]}
            />
          )}
        </p>
        <ErroDoEnvio mensagem={erroGeral} />
        <BotaoEnviar
          enviando={agendar.isPending}
          texto="Confirmar agendamento"
          textoEnviando="Agendando…"
          aoPressionar={() => (pressionouEnviar.current = true)}
        />
      </div>
    </form>
  )
}

// --- Com pedido ativo ------------------------------------------------------------------------

function Remarcar({ atendimento, aoTerminar }: { atendimento: Atendimento; aoTerminar: () => void }) {
  const id = useId()
  const config = useConfiguracoes()
  const { hoje, dias } = useDias(config.data)
  const remarcar = useRemarcar()
  const [dataEscolhida, setData] = useState<string | null>(null)
  const [horario, setHorario] = useState<string | null>(null)
  const [erro, setErro] = useState<string | null>(null)
  const data = dataEscolhida ?? (dias.includes(atendimento.data_agendada) ? atendimento.data_agendada : dias[0]) ?? null
  const titulo = useRef<HTMLHeadingElement>(null)

  // Ao abrir, o foco vai para o título da escolha (o botão "Remarcar" some da tela).
  useEffect(() => {
    if (!config.isPending) titulo.current?.focus()
  }, [config.isPending])

  function enviar(evento: FormEvent) {
    evento.preventDefault()
    if (remarcar.isPending) return
    if (data === null || horario === null) {
      setErro('Escolha um horário')
      document.getElementById(`${id}-horario-primeiro`)?.focus()
      return
    }
    remarcar.mutate(
      { id: atendimento.id, data, horario },
      {
        onSuccess: (novo) => {
          toast(`Remarcado para ${diaPorExtenso(novo.data_agendada, hoje)} às ${novo.horario_agendado}`)
          aoTerminar()
        },
        onError: (e) => {
          if (ehErroDeHorario(e)) setHorario(null)
        },
      },
    )
  }

  if (config.isPending) return <Esqueleto className="h-40" />
  if (config.isError) {
    return <ErroAoCarregar mensagem={mensagemAmigavel(config.error)} aoTentarDeNovo={() => void config.refetch()} />
  }

  return (
    <form noValidate onSubmit={enviar} aria-labelledby={`${id}-titulo`} className="space-y-6 border-t pt-6">
      <h3 id={`${id}-titulo`} ref={titulo} tabIndex={-1} className="text-xl font-bold tracking-tight focus:outline-none">
        Escolha a nova data
      </h3>
      <p className="-mt-4 text-muted-foreground">
        Seu horário atual: {diaPorExtenso(atendimento.data_agendada, hoje)} às{' '}
        <span className="numeros">{atendimento.horario_agendado}</span>.
      </p>
      <EscolhaDeData
        id={`${id}-data`}
        dias={dias}
        hoje={hoje}
        valor={data}
        aoMudar={(d) => {
          setData(d)
          setHorario(null)
        }}
      />
      <EscolhaDeHorario
        id={`${id}-horario`}
        data={data}
        valor={horario}
        atual={{ data: atendimento.data_agendada, horario: atendimento.horario_agendado }}
        aoMudar={(h) => {
          setHorario(h)
          setErro(null)
        }}
        erro={erro}
      />
      <div className="space-y-3">
        <ErroDoEnvio mensagem={remarcar.isError ? mensagemAmigavel(remarcar.error) : null} />
        <div className="flex flex-col gap-3 sm:flex-row-reverse">
          <BotaoEnviar
            enviando={remarcar.isPending}
            texto="Confirmar nova data"
            textoEnviando="Remarcando…"
            aoPressionar={() => {}}
          />
          <Button type="button" variant="ghost" size="lg" className="sm:w-auto" onClick={aoTerminar}>
            Voltar
          </Button>
        </div>
      </div>
    </form>
  )
}

function CancelarAgendamento({ atendimento, quando }: { atendimento: Atendimento; quando: string }) {
  const [aberto, setAberto] = useState(false)
  const cancelar = useMudarStatus()

  function confirmar() {
    if (cancelar.isPending) return
    // Ao cancelar, o cartão some (a lista atualiza) antes dos callbacks do mutate: usa a promessa.
    cancelar
      .mutateAsync({ id: atendimento.id, status: 'cancelado', statusAtual: atendimento.status })
      .then(
        () => {
          setAberto(false)
          toast('Agendamento cancelado')
          focarTitulo()
        },
        () => {}, // o erro aparece no próprio diálogo (cancelar.isError)
      )
  }

  return (
    <AlertDialog
      open={aberto}
      onOpenChange={(valor) => {
        setAberto(valor)
        if (!valor) cancelar.reset()
      }}
    >
      <AlertDialogTrigger asChild>
        <Button variant="ghost" size="lg" className="text-destructive hover:bg-destructive-soft hover:text-destructive">
          <X aria-hidden="true" className="size-5" />
          Cancelar agendamento
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent className="data-[size=default]:max-w-[calc(100%-2rem)] data-[size=default]:sm:max-w-md">
        <AlertDialogHeader className="place-items-start text-left">
          <AlertDialogTitle className="text-xl leading-snug font-bold">Cancelar o agendamento?</AlertDialogTitle>
          <AlertDialogDescription className="text-base">
            A lavagem de {quando} será cancelada e o horário fica livre para outra pessoa.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <ErroDoEnvio mensagem={cancelar.isError ? mensagemAmigavel(cancelar.error) : null} />
        {/* "Voltar" recebe o foco ao abrir e vem primeiro no celular: o caminho fácil não é o destrutivo. */}
        <AlertDialogFooter className="flex-col">
          <AlertDialogCancel size="lg">Voltar</AlertDialogCancel>
          <Button
            variant="destructive"
            size="lg"
            className="aria-disabled:cursor-wait"
            onClick={confirmar}
            aria-disabled={cancelar.isPending || undefined}
            aria-busy={cancelar.isPending || undefined}
          >
            {cancelar.isPending ? 'Cancelando…' : 'Sim, cancelar'}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

function Linha({ rotulo, children }: { rotulo: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-4">
      <dt className="text-sm text-muted-foreground sm:w-28 sm:pt-0.5">{rotulo}</dt>
      <dd className="font-semibold">{children}</dd>
    </div>
  )
}

/** "16:00" + 15 min → "16:15". */
function somarMinutos(horario: string, minutos: number): string {
  const [h = 0, m = 0] = horario.split(':').map(Number)
  const total = h * 60 + m + minutos
  return `${String(Math.floor(total / 60) % 24).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`
}

const ETAPAS: { status: StatusAtendimento; nome: string }[] = [
  { status: 'agendado', nome: 'Agendado' },
  { status: 'aguardando', nome: 'Na fila' },
  { status: 'em_lavagem', nome: 'Lavando' },
  { status: 'concluido', nome: 'Pronto' },
]

/**
 * Agendado → Na fila → Lavando → Pronto. A etapa atual tem `aria-current="step"`, número em
 * destaque e o nome em negrito; as anteriores ganham um ícone de check (nunca só a cor).
 */
function Etapas({ status }: { status: StatusAtendimento }) {
  const atual = ETAPAS.findIndex((e) => e.status === status)
  // "Pronto" é o fim: a última etapa já está cumprida, então ganha o check como as anteriores.
  const terminou = status === 'concluido'
  return (
    <ol aria-label="Etapas da lavagem" className="grid grid-cols-4 gap-1">
      {ETAPAS.map((etapa, i) => {
        const feita = i < atual
        const agora = i === atual
        return (
          <li
            key={etapa.status}
            aria-current={agora ? 'step' : undefined}
            className="flex flex-col items-center gap-1.5 text-center"
          >
            <span
              className={cn(
                'flex h-1.5 w-full rounded-full',
                feita || agora ? 'bg-primary' : 'bg-muted',
              )}
              aria-hidden="true"
            />
            <span
              className={cn(
                'flex size-8 items-center justify-center rounded-full border-2 text-sm font-bold',
                agora && 'border-primary bg-primary text-primary-foreground',
                feita && 'border-primary text-primary',
                !feita && !agora && 'border-border text-muted-foreground',
              )}
              aria-hidden="true"
            >
              {feita || (agora && terminou) ? <Check className="size-4" /> : i + 1}
            </span>
            <span className={cn('text-sm', agora ? 'font-bold text-foreground' : 'text-muted-foreground')}>
              {etapa.nome}
              {feita && <span className="sr-only"> (feito)</span>}
              {agora && <span className="sr-only"> (agora)</span>}
            </span>
          </li>
        )
      })}
    </ol>
  )
}

function Situacao({
  icone,
  titulo,
  previsao,
  texto,
}: {
  icone: ReactNode
  titulo: string
  previsao?: ReactNode
  texto?: ReactNode
}) {
  return (
    <div className="mt-6 flex items-start gap-3">
      {icone}
      <div>
        <p className="text-2xl font-bold tracking-tight">{titulo}</p>
        {previsao && <p className="mt-1 text-lg font-semibold">{previsao}</p>}
        {texto && <p className="mt-1 text-muted-foreground">{texto}</p>}
      </div>
    </div>
  )
}

type MeuLugar = NonNullable<FilaDoCliente['meu']>

/**
 * O tempo previsto do próprio atendimento (seção 8), só com a previsão ligada. "Por volta de" e
 * "cerca de": a estimativa não promete exatidão. Atrasado nunca mostra um horário no passado.
 */
function textoDaPrevisao(lugar: MeuLugar | null): ReactNode {
  if (!lugar) return null
  if (lugar.atrasado) return 'Está levando um pouco mais que o previsto'
  if (!lugar.previsto) return null
  // O mesmo texto na fila e lavando: "Pronto por volta de 14:35".
  const hora = <span className="numeros">{horaEmRecife(lugar.previsto)}</span>
  return (
    <>
      Pronto por volta de {hora}
      {/* Na fila, "(cerca de 25 min)" embaixo. Os minutos mudam a cada atualização: ficam fora da
          leitura automática (a frase está numa região aria-live), para o leitor de tela não repetir
          tudo a cada minuto. O horário já diz o mesmo. */}
      {lugar.status === 'aguardando' && lugar.minutos_restantes !== null && (
        <span aria-hidden="true" className="block text-base font-normal text-muted-foreground">
          ({cercaDe(lugar.minutos_restantes)})
        </span>
      )}
    </>
  )
}

/**
 * Lavando ou pronto, com o PIX na mensagem de início: o cartão de status diz que falta pagar e
 * leva ao painel da mensagem (valor, para quem, chave e o "Copiar chave PIX"), que fica logo abaixo.
 */
function AvisoDePagamento({ atendimento }: { atendimento: Atendimento }) {
  const mensagens = useMensagens(true)
  const comPix = mensagens.data?.some(
    (m) => m.atendimento_id === atendimento.id && m.tipo === 'iniciou' && !m.retirada && m.pix !== null,
  )
  if (!comPix) return null
  return (
    <p className="mt-4 flex items-start gap-3 rounded-lg bg-accent px-3 py-2.5">
      <QrCode aria-hidden="true" className="mt-0.5 size-5 shrink-0 text-accent-foreground" />
      <span>
        Pagamento por PIX
        {atendimento.preco_centavos !== null && (
          <>
            : <span className="numeros font-semibold">{formatarPreco(atendimento.preco_centavos)}</span>
          </>
        )}
        .{' '}
        <a
          href={`#${ID_DO_PAGAMENTO}`}
          onClick={(evento) => {
            const painel = document.getElementById(ID_DO_PAGAMENTO)
            if (!painel) return
            evento.preventDefault()
            painel.scrollIntoView({ block: 'center', behavior: 'smooth' })
            painel.focus({ preventScroll: true })
          }}
          className="-my-2.5 inline-block py-2.5 font-semibold whitespace-nowrap text-accent-foreground underline underline-offset-2 hover:decoration-2"
        >
          Ver a chave PIX
        </a>
      </span>
    </p>
  )
}

function PedidoAtivo({ atendimento }: { atendimento: Atendimento }) {
  const config = useConfiguracoes()
  const naFila = atendimento.status === 'aguardando'
  const lavando = atendimento.status === 'em_lavagem'
  // A posição só existe na fila; a previsão, na fila e em lavagem.
  const lugar = useMinhaPosicao(naFila || lavando)
  const meu = lugar.data?.meu?.atendimento_id === atendimento.id ? lugar.data.meu : null
  const posicao = meu?.status === 'aguardando' ? meu.posicao : null
  const previsao = meu?.status === atendimento.status ? textoDaPrevisao(meu) : null
  const [remarcando, setRemarcando] = useState(false)
  const botaoRemarcar = useRef<HTMLButtonElement>(null)
  const voltando = useRef(false)

  // Ao sair do Remarcar (Voltar ou remarcado), o foco volta ao botão que abriu, não ao <body>.
  useEffect(() => {
    if (!remarcando && voltando.current) {
      voltando.current = false
      botaoRemarcar.current?.focus()
    }
  }, [remarcando])
  const hoje = hojeEmRecife()
  const quando = `${diaPorExtenso(atendimento.data_agendada, hoje)} às ${atendimento.horario_agendado}`
  const agendado = atendimento.status === 'agendado'
  const icone = 'mt-1 size-7 shrink-0 text-primary'

  return (
    <article aria-labelledby="pedido-titulo" className="rounded-xl border bg-card p-4 shadow-sm sm:p-6">
      <h2 id="pedido-titulo" className="sr-only">
        Sua lavagem
      </h2>
      <Etapas status={atendimento.status} />

      {/* A frase de status é anunciada quando muda (a tela atualiza sozinha, ao vivo). */}
      <div aria-live="polite" aria-atomic="true">
        {naFila ? (
          <Situacao
            icone={<Hourglass aria-hidden="true" className={icone} />}
            titulo={posicao ? `Posição na fila: ${ordinal(posicao)}` : 'Você está na fila'}
            previsao={previsao}
            texto={
              atendimento.chegada_em && (
                <>
                  Chegada registrada às <span className="numeros">{horaEmRecife(atendimento.chegada_em)}</span>.
                  {lugar.isError
                    ? ' Não deu para ver a sua posição agora; tentamos de novo em instantes.'
                    : posicao === 1
                      ? ' Você é o próximo a lavar.'
                      : ' A posição atualiza sozinha.'}
                </>
              )
            }
          />
        ) : atendimento.status === 'em_lavagem' ? (
          <Situacao
            icone={<Droplets aria-hidden="true" className={icone} />}
            titulo="Seu carro está sendo lavado"
            previsao={previsao}
            texto={
              atendimento.iniciado_em && (
                <>
                  Começou às <span className="numeros">{horaEmRecife(atendimento.iniciado_em)}</span>.
                </>
              )
            }
          />
        ) : atendimento.status === 'concluido' ? (
          <Situacao
            icone={<CircleCheck aria-hidden="true" className="mt-1 size-7 shrink-0 text-success" />}
            titulo="Seu carro está pronto para retirada"
            texto={
              atendimento.concluido_em && (
                <>
                  Ficou pronto às <span className="numeros">{horaEmRecife(atendimento.concluido_em)}</span>. É só
                  passar no balcão.
                </>
              )
            }
          />
        ) : null}
      </div>
      {(lavando || atendimento.status === 'concluido') && <AvisoDePagamento atendimento={atendimento} />}
      {agendado ? (
        <div className="mt-6 flex items-start gap-3">
          <CalendarClock aria-hidden="true" className="mt-1 size-7 shrink-0 text-primary" />
          <div>
            <p className="text-2xl font-bold tracking-tight first-letter:uppercase">{quando}</p>
            {config.data && atendimento.horario_agendado && (
              <p className="mt-1 text-muted-foreground">
                {/* O horário marcado é o combinado; a tolerância é a margem (o operador pode marcar
                    "Não compareceu" a partir do horário, P5, e o sistema marca sozinho no fim dela). */}
                Chegue às <span className="numeros font-semibold text-foreground">{atendimento.horario_agendado}</span>{' '}
                (tolerância até{' '}
                <span className="numeros">{somarMinutos(atendimento.horario_agendado, config.data.tolerancia_min)}</span>).
                Depois disso, o horário fica livre para outra pessoa.
              </p>
            )}
          </div>
        </div>
      ) : null}

      <dl className="mt-6 space-y-3 border-t pt-4">
        <Linha rotulo="Lavagem">
          <span className="flex flex-wrap items-center gap-x-2">
            <Droplets aria-hidden="true" className="size-4 text-muted-foreground" />
            {atendimento.servico_nome}
            {atendimento.preco_centavos !== null && (
              <span className="numeros font-normal whitespace-nowrap text-muted-foreground">
                · {formatarPreco(atendimento.preco_centavos)}
              </span>
            )}
          </span>
        </Linha>
        <Linha rotulo="Carro">
          <span className="inline-flex items-center gap-2">
            <CarFront aria-hidden="true" className="size-4 text-muted-foreground" />
            {atendimento.modelo} <span className="numeros font-normal text-muted-foreground">· {atendimento.placa}</span>
          </span>
        </Linha>
      </dl>

      {agendado &&
        (remarcando ? (
          <div className="mt-6">
            <Remarcar
              atendimento={atendimento}
              aoTerminar={() => {
                voltando.current = true
                setRemarcando(false)
              }}
            />
          </div>
        ) : (
          <div className="mt-6 flex flex-col gap-3 sm:flex-row">
            <Button ref={botaoRemarcar} variant="outline" size="lg" onClick={() => setRemarcando(true)}>
              <CalendarClock aria-hidden="true" className="size-5" />
              Remarcar
            </Button>
            <CancelarAgendamento atendimento={atendimento} quando={quando} />
          </div>
        ))}
    </article>
  )
}

/**
 * Depois da entrega, a jornada fecha aqui: o agradecimento do lava-jato e o caminho para a
 * próxima lavagem. Fica na tela (e o chat também) até o cliente agendar de novo.
 */
const COMO_PAGOU: Record<NonNullable<Atendimento['forma_pagamento']>, string> = {
  pix: 'pago no PIX',
  dinheiro: 'pago em dinheiro',
  debito: 'pago no débito',
  credito: 'pago no crédito',
}

function LavagemEntregue({ atendimento, aoAgendar }: { atendimento: Atendimento; aoAgendar: () => void }) {
  const mensagens = useMensagens(true)
  const agradecimento = mensagens.data
    ?.filter((m) => m.atendimento_id === atendimento.id && m.tipo === 'entrega' && !m.retirada)
    .at(-1)
  const hoje = hojeEmRecife()
  const dia = atendimento.entregue_em ? hojeEmRecife(new Date(atendimento.entregue_em)) : null

  return (
    <article aria-labelledby="entregue-titulo" className="rounded-xl border bg-card p-4 shadow-sm sm:p-6">
      <div aria-live="polite" aria-atomic="true" className="flex items-start gap-3">
        <PartyPopper aria-hidden="true" className="mt-1 size-7 shrink-0 text-success" />
        <div>
          <h2 id="entregue-titulo" className="text-2xl font-bold tracking-tight">
            Lavagem entregue
          </h2>
          {atendimento.entregue_em && dia && (
            <p className="mt-1 text-muted-foreground">
              {atendimento.modelo} <span className="numeros">· {atendimento.placa}</span> · entregue{' '}
              {dia === hoje ? 'hoje' : diaPorExtenso(dia)} às{' '}
              <span className="numeros">{horaEmRecife(atendimento.entregue_em)}</span>.
            </p>
          )}
          {/* O comprovante que o agradecimento não traz (ele nunca fala de dinheiro): o que foi pago. */}
          {atendimento.preco_centavos !== null && atendimento.forma_pagamento && (
            <p className="mt-1 font-semibold">
              {atendimento.servico_nome} ·{' '}
              <span className="numeros whitespace-nowrap">{formatarPreco(atendimento.preco_centavos)}</span> ·{' '}
              {COMO_PAGOU[atendimento.forma_pagamento]}
            </p>
          )}
        </div>
      </div>
      {agradecimento?.texto && (
        <blockquote className="mt-5 rounded-lg bg-muted px-4 py-3 break-words whitespace-pre-line">
          {agradecimento.texto}
        </blockquote>
      )}
      <Button size="lg" className="mt-6 h-14 w-full text-lg sm:w-auto" onClick={aoAgendar}>
        <CalendarPlus aria-hidden="true" className="size-5" />
        Agendar nova lavagem
      </Button>
    </article>
  )
}

/**
 * /cliente: sem pedido ativo, "Agendar lavagem" (uma ação principal: Confirmar agendamento);
 * com pedido, o cartão com o status em linguagem simples, Remarcar e Cancelar (só em agendado).
 * Logo depois da entrega, o cartão "Lavagem entregue" até o cliente tocar "Agendar nova lavagem".
 */
export function Cliente() {
  useTempoReal()
  const meus = useMeusAtendimentos()
  const ativo = meus.data?.find((a) => STATUS_ATIVOS.includes(a.status))
  // O mais recente foi entregue e ainda não há outro: mostra o fechamento da jornada.
  const ultimo = meus.data?.[0]
  const [agendarDeNovo, setAgendarDeNovo] = useState<number | null>(null)
  const entregue = !ativo && ultimo?.status === 'entregue' && agendarDeNovo !== ultimo.id ? ultimo : null
  useTituloDaPagina(meus.data && !ativo && !entregue ? 'Agendar lavagem' : 'Minha lavagem')

  if (meus.isPending) {
    return (
      <section aria-labelledby="titulo-pagina" className="mx-auto max-w-3xl">
        <Titulo texto="Minha lavagem" />
        <Carregando rotulo="Carregando a sua lavagem…">
          <Esqueleto className="h-48" />
        </Carregando>
      </section>
    )
  }
  if (meus.isError) {
    return (
      <section aria-labelledby="titulo-pagina" className="mx-auto max-w-3xl">
        <Titulo texto="Minha lavagem" />
        <ErroAoCarregar
          mensagem={`Não deu para carregar a sua lavagem. ${mensagemAmigavel(meus.error)}`}
          aoTentarDeNovo={() => void meus.refetch()}
          tentando={meus.isFetching}
        />
      </section>
    )
  }

  if (ativo) {
    return (
      <section aria-labelledby="titulo-pagina" className="mx-auto max-w-3xl">
        <Titulo texto="Minha lavagem" />
        <PedidoAtivo atendimento={ativo} />
        <MensagensDoBot atendimentoId={ativo.id} valorCentavos={ativo.preco_centavos} />
      </section>
    )
  }

  if (entregue) {
    return (
      <section aria-labelledby="titulo-pagina" className="mx-auto max-w-3xl">
        <Titulo texto="Minha lavagem" />
        <LavagemEntregue
          atendimento={entregue}
          aoAgendar={() => {
            setAgendarDeNovo(entregue.id)
            focarTitulo()
          }}
        />
        <MensagensDoBot atendimentoId={entregue.id} valorCentavos={entregue.preco_centavos} />
      </section>
    )
  }

  return (
    <section aria-labelledby="titulo-pagina" className="mx-auto max-w-3xl">
      <Titulo texto="Agendar lavagem" apoio="Escolha a lavagem, o dia e o horário. Leva menos de um minuto." />
      <Agendar ultimo={meus.data[0]} />
    </section>
  )
}
