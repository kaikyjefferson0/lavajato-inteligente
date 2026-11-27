import { CalendarClock, CarFront, Droplets, Hourglass, X } from 'lucide-react'
import { useId, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { CartoesDeServico, EscolhaDeData, EscolhaDeHorario, SeloDeStatus } from '@/components/agenda/Escolhas'
import { Carregando, ErroAoCarregar, Esqueleto } from '@/components/estado/Estados'
import { CaixaDeMarcar } from '@/components/formulario/CaixaDeMarcar'
import { Campo } from '@/components/formulario/Campo'
import { BotaoEnviar, ErroDoEnvio } from '@/components/formulario/Envio'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  diaPorExtenso,
  ehErroDeHorario,
  formatarPreco,
  hojeEmRecife,
  horaEmRecife,
  mensagemAmigavel,
  proximosDiasAbertos,
  STATUS_ATIVOS,
  useAgendar,
  useConfiguracoes,
  useMeusAtendimentos,
  useMudarStatus,
  useRemarcar,
  useServicos,
  type Atendimento,
  type Configuracoes,
} from '@/lib/agenda'
import { errosDeCampo, useUsuarioAtual } from '@/lib/auth'
import { focarPrimeiroErro, type Erros } from '@/lib/formulario'
import { useTituloDaPagina } from '@/lib/titulo'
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

function Titulo({ texto, apoio }: { texto: string; apoio?: string }) {
  return (
    <header className="mb-6">
      <h1 id="titulo-pagina" className="text-2xl font-bold tracking-tight">
        {texto}
      </h1>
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
    agendar.mutate(
      {
        servico_id: servico,
        data,
        horario,
        placa,
        modelo: modelo.trim(),
        avisar_whatsapp: !jaConsentiu && avisar,
      },
      {
        onSuccess: (criado) => {
          toast(`Lavagem agendada para ${diaPorExtenso(criado.data_agendada, hoje)} às ${criado.horario_agendado}`)
          focarTitulo()
        },
        onError: (erro) => {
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
      <h2 id={`${id}-titulo`} className="text-xl font-bold tracking-tight">
        Escolha a nova data
      </h2>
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
    cancelar.mutate(
      { id: atendimento.id, status: 'cancelado', statusAtual: atendimento.status },
      {
        onSuccess: () => {
          setAberto(false)
          toast('Agendamento cancelado')
          focarTitulo()
        },
      },
    )
  }

  return (
    <Dialog
      open={aberto}
      onOpenChange={(valor) => {
        setAberto(valor)
        if (!valor) cancelar.reset()
      }}
    >
      <Button variant="ghost" size="lg" className="text-destructive hover:bg-destructive-soft hover:text-destructive" onClick={() => setAberto(true)}>
        <X aria-hidden="true" className="size-5" />
        Cancelar agendamento
      </Button>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="text-xl leading-snug font-bold">Cancelar o agendamento?</DialogTitle>
          <DialogDescription className="text-base">
            A lavagem de {quando} será cancelada e o horário fica livre para outra pessoa.
          </DialogDescription>
        </DialogHeader>
        <ErroDoEnvio mensagem={cancelar.isError ? mensagemAmigavel(cancelar.error) : null} />
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline" size="lg">
              Voltar
            </Button>
          </DialogClose>
          <Button
            size="lg"
            className="bg-destructive text-white hover:bg-destructive/90 aria-disabled:cursor-wait"
            onClick={confirmar}
            aria-disabled={cancelar.isPending || undefined}
            aria-busy={cancelar.isPending || undefined}
          >
            {cancelar.isPending ? 'Cancelando…' : 'Sim, cancelar'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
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

function PedidoAtivo({ atendimento }: { atendimento: Atendimento }) {
  const config = useConfiguracoes()
  const [remarcando, setRemarcando] = useState(false)
  const hoje = hojeEmRecife()
  const quando = `${diaPorExtenso(atendimento.data_agendada, hoje)} às ${atendimento.horario_agendado}`
  const agendado = atendimento.status === 'agendado'
  const naFila = atendimento.status === 'aguardando'

  return (
    <article aria-labelledby="pedido-titulo" className="rounded-xl border bg-card p-4 shadow-sm sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="pedido-titulo" className="sr-only">
          Sua lavagem
        </h2>
        <SeloDeStatus status={atendimento.status} />
      </div>

      {naFila ? (
        <div className="mt-4 flex items-start gap-3">
          <Hourglass aria-hidden="true" className="mt-1 size-7 shrink-0 text-primary" />
          <div>
            <p className="text-2xl font-bold tracking-tight">Você está na fila</p>
            {atendimento.chegada_em && (
              <p className="mt-1 text-muted-foreground">
                Chegada registrada às <span className="numeros">{horaEmRecife(atendimento.chegada_em)}</span>. A
                posição e a previsão aparecem aqui em breve.
              </p>
            )}
          </div>
        </div>
      ) : agendado ? (
        <div className="mt-4 flex items-start gap-3">
          <CalendarClock aria-hidden="true" className="mt-1 size-7 shrink-0 text-primary" />
          <div>
            <p className="text-2xl font-bold tracking-tight first-letter:uppercase">{quando}</p>
            {config.data && (
              <p className="mt-1 text-muted-foreground">
                Chegue no horário. Depois de {config.data.tolerancia_min} minutos de atraso, o horário é liberado.
              </p>
            )}
          </div>
        </div>
      ) : (
        <p className="mt-4 text-2xl font-bold tracking-tight">{quando}</p>
      )}

      <dl className="mt-6 space-y-3 border-t pt-4">
        <Linha rotulo="Lavagem">
          <span className="inline-flex items-center gap-2">
            <Droplets aria-hidden="true" className="size-4 text-muted-foreground" />
            {atendimento.servico_nome}
            {atendimento.preco_centavos !== null && (
              <span className="numeros font-normal text-muted-foreground">· {formatarPreco(atendimento.preco_centavos)}</span>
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
            <Remarcar atendimento={atendimento} aoTerminar={() => setRemarcando(false)} />
          </div>
        ) : (
          <div className="mt-6 flex flex-col gap-3 sm:flex-row">
            <Button variant="outline" size="lg" onClick={() => setRemarcando(true)}>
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
 * /cliente: sem pedido ativo, "Agendar lavagem" (uma ação principal: Confirmar agendamento);
 * com pedido, o cartão com o status em linguagem simples, Remarcar e Cancelar (só em agendado).
 */
export function Cliente() {
  const meus = useMeusAtendimentos()
  const ativo = meus.data?.find((a) => STATUS_ATIVOS.includes(a.status))
  useTituloDaPagina(meus.data && !ativo ? 'Agendar lavagem' : 'Minha lavagem')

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
