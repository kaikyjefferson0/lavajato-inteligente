import { CarFront, Check, Plus, UserX } from 'lucide-react'
import { useId, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { toast } from 'sonner'
import { CartoesDeServico, SeloDeStatus } from '@/components/agenda/Escolhas'
import { Carregando, ErroAoCarregar, Esqueleto, Vazio } from '@/components/estado/Estados'
import { CaixaDeMarcar } from '@/components/formulario/CaixaDeMarcar'
import { Campo } from '@/components/formulario/Campo'
import { BotaoEnviar, ErroDoEnvio } from '@/components/formulario/Envio'
import { Badge } from '@/components/ui/badge'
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
  hojeEmRecife,
  horaEmRecife,
  mensagemAmigavel,
  useAtendimentosDoDia,
  useCadastrarBalcao,
  useMudarStatus,
  useServicos,
  type Atendimento,
} from '@/lib/agenda'
import { errosDeCampo } from '@/lib/auth'
import { focarPrimeiroErro, type Erros } from '@/lib/formulario'
import { useTituloDaPagina } from '@/lib/titulo'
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
    <p className="flex flex-wrap items-center gap-x-2 text-muted-foreground">
      <CarFront aria-hidden="true" className="size-4 shrink-0" />
      <span>{atendimento.modelo}</span>
      {/* Cada "·" fica preso ao item seguinte: quando a linha quebra, ele não sobra no fim. */}
      <span className="whitespace-nowrap">
        <span aria-hidden="true">· </span>
        <span className="numeros font-semibold text-foreground">{atendimento.placa}</span>
      </span>
      <span className="whitespace-nowrap">
        <span aria-hidden="true">· </span>
        {atendimento.servico_nome}
      </span>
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
 * Foca o próximo "Chegou" da lista (ou a própria lista): o botão tocado some depois da ação.
 * O do atendimento que acabou de mudar fica de fora, mesmo que a lista ainda não tenha atualizado.
 */
function focarProximaAcao(lista: HTMLElement | null, feito: number) {
  requestAnimationFrame(() => {
    const proximo = lista?.querySelector<HTMLElement>(`[data-acao="chegou"]:not([data-atendimento="${feito}"])`)
    ;(proximo ?? lista)?.focus()
  })
}

function AgendaDoDia({ itens }: { itens: Atendimento[] }) {
  const id = useId()
  const mudar = useMudarStatus()
  const lista = useRef<HTMLUListElement>(null)
  const [emAndamento, setEmAndamento] = useState<number | null>(null)
  const agendados = itens.filter((a) => a.origem === 'app' && a.horario_agendado)
  // "Não compareceu" só a partir do horário marcado (a API recusa antes): ninguém está atrasado ainda.
  const agora = horaEmRecife(new Date())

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
        onSettled: () => {
          setEmAndamento(null)
          focarProximaAcao(lista.current, atendimento.id)
        },
      },
    )
  }

  if (agendados.length === 0) {
    return <Vazio titulo="Nenhum agendamento para hoje" texto="Quem chegar sem agendar entra pelo botão Cliente no balcão." />
  }

  return (
    <ul ref={lista} tabIndex={-1} className="space-y-3 focus:outline-none" aria-label="Agenda do dia">
      {agendados.map((a) => {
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
  )
}

function Fila({ itens }: { itens: Atendimento[] }) {
  const naFila = itens
    .filter((a) => a.status === 'aguardando')
    .sort((x, y) => (x.chegada_em ?? '').localeCompare(y.chegada_em ?? '') || x.id - y.id)

  if (naFila.length === 0) {
    return <Vazio titulo="Ninguém na fila" texto="Quando um cliente chegar, toque em Chegou na Agenda do dia." />
  }
  return (
    <ol className="space-y-3" aria-label="Fila por ordem de chegada">
      {naFila.map((a, posicao) => (
        <Item
          key={a.id}
          inicio={
            <span className="numeros text-3xl font-bold">
              <span className="sr-only">Posição </span>
              {posicao + 1}º
            </span>
          }
        >
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-lg font-semibold">{a.nome_cliente}</p>
            {a.cliente_novo !== null && (
              <Badge variant={a.cliente_novo ? 'info' : 'secondary'}>{a.cliente_novo ? 'Novo' : 'Retorno'}</Badge>
            )}
            {a.origem === 'balcao' && <Badge variant="outline">Balcão</Badge>}
          </div>
          <DadosDoCarro atendimento={a} />
          {a.chegada_em && (
            <p className="text-sm text-muted-foreground">
              Chegou às <span className="numeros">{horaEmRecife(a.chegada_em)}</span>
            </p>
          )}
        </Item>
      ))}
    </ol>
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

function EmBreve({ texto }: { texto: string }) {
  return <Vazio titulo="Disponível em breve" texto={texto} />
}

/** /operador (operador e admin): Agenda do dia com "Chegou", Fila, e o balcão. */
export function Operador() {
  useTituloDaPagina('Operação')
  const hoje = hojeEmRecife()
  const doDia = useAtendimentosDoDia(hoje)
  const [aba, setAba] = useState<Aba>('agenda')
  const itens = doDia.data ?? []
  const naAgenda = itens.filter((a) => a.origem === 'app' && a.status === 'agendado').length
  const naFila = itens.filter((a) => a.status === 'aguardando').length

  function conteudo(lista: (itens: Atendimento[]) => ReactNode) {
    if (doDia.isPending) {
      return (
        <Carregando rotulo="Carregando a agenda do dia…">
          {Array.from({ length: 3 }, (_, i) => (
            <Esqueleto key={i} className="h-24" />
          ))}
        </Carregando>
      )
    }
    if (doDia.isError) {
      return (
        <ErroAoCarregar
          mensagem={`Não deu para carregar a agenda. ${mensagemAmigavel(doDia.error)}`}
          aoTentarDeNovo={() => void doDia.refetch()}
          tentando={doDia.isFetching}
        />
      )
    }
    return lista(itens)
  }

  return (
    <section aria-labelledby="titulo-pagina" className="space-y-6">
      <header className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 id="titulo-pagina" className="text-2xl font-bold tracking-tight">
            Operação
          </h1>
          <p className="mt-1 text-muted-foreground first-letter:uppercase">{diaPorExtenso(hoje)}</p>
        </div>
        <ClienteNoBalcao aoCadastrar={() => setAba('fila')} />
      </header>

      <Tabs value={aba} onValueChange={(v) => setAba(v as Aba)}>
        <TabsList className="grid h-auto w-full grid-cols-2 sm:grid-cols-4">
          <TabsTrigger value="agenda">
            Agenda do dia
            {doDia.data && (
              <Badge variant="outline" className="numeros bg-card">
                {naAgenda}
                <span className="sr-only"> para chegar</span>
              </Badge>
            )}
          </TabsTrigger>
          <TabsTrigger value="fila">
            Fila
            {doDia.data && (
              <Badge variant="outline" className="numeros bg-card">
                {naFila}
                <span className="sr-only"> na fila</span>
              </Badge>
            )}
          </TabsTrigger>
          <TabsTrigger value="lavagem">Em lavagem</TabsTrigger>
          <TabsTrigger value="prontos">Prontos</TabsTrigger>
        </TabsList>
        <TabsContent value="agenda" className="mt-4">
          {conteudo((lista) => (
            <AgendaDoDia itens={lista} />
          ))}
        </TabsContent>
        <TabsContent value="fila" className="mt-4">
          {conteudo((lista) => (
            <Fila itens={lista} />
          ))}
        </TabsContent>
        <TabsContent value="lavagem" className="mt-4">
          <EmBreve texto="Aqui vão aparecer os carros nas vagas, com o botão Concluir." />
        </TabsContent>
        <TabsContent value="prontos" className="mt-4">
          <EmBreve texto="Aqui vão aparecer os carros prontos, com a entrega e o pagamento." />
        </TabsContent>
      </Tabs>
    </section>
  )
}
