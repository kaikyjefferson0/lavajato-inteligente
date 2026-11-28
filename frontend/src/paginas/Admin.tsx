import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CircleAlert, Construction, Info, Wrench } from 'lucide-react'
import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { Link, useBlocker } from 'react-router'
import { toast } from 'sonner'
import { Carregando, ErroAoCarregar, Esqueleto } from '@/components/estado/Estados'
import { Campo } from '@/components/formulario/Campo'
import { BotaoEnviar, ErroDoEnvio } from '@/components/formulario/Envio'
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { api, ErroApi } from '@/lib/api'
import {
  CHAVES,
  mensagemAmigavel,
  useConfiguracoes,
  type Configuracoes,
  type Pendencia,
  type Servico,
} from '@/lib/agenda'
import { registrarPerguntaDeSaida } from '@/lib/saida'
import { useTituloDaPagina } from '@/lib/titulo'
import { cn } from '@/lib/utils'

const TODOS_OS_SERVICOS = ['servicos', 'todos'] as const

/** Todos os tipos de lavagem, inclusive os inativos (só o admin pede). */
function useTodosOsServicos() {
  return useQuery({
    queryKey: TODOS_OS_SERVICOS,
    queryFn: async () => (await api.get<{ itens: Servico[] }>('/servicos?incluir_inativos=true')).itens,
  })
}

// --- Regras do formulário (as mesmas faixas da API) -----------------------------------------

const VAGAS = { min: 1, max: 20 }
const TEMPO = { min: 5, max: 240 }

function numero(texto: string): number | null {
  return /^\d+$/.test(texto.trim()) ? Number(texto.trim()) : null
}

function validarVagas(texto: string): string | null {
  const n = numero(texto)
  if (n === null || n < VAGAS.min || n > VAGAS.max) return `Informe um número de ${VAGAS.min} a ${VAGAS.max}`
  return null
}

/** Vazio só vale para quem ainda não tinha tempo (a API não aceita apagar). */
function validarTempo(texto: string, tinha: boolean): string | null {
  if (!texto.trim()) return tinha ? `Informe o tempo, de ${TEMPO.min} a ${TEMPO.max} minutos` : null
  const n = numero(texto)
  if (n === null || n < TEMPO.min || n > TEMPO.max) return `Informe de ${TEMPO.min} a ${TEMPO.max} minutos`
  return null
}

/** O que falta para ligar, calculado com o que está digitado (a API confere de novo). */
function pendenciasLocais(vagas: string, servicos: Servico[], tempos: Record<number, string>): Pendencia[] {
  const lista: Pendencia[] = []
  if (!vagas.trim()) lista.push({ campo: 'vagas', mensagem: 'Informe quantos carros são lavados ao mesmo tempo' })
  else if (validarVagas(vagas)) {
    lista.push({ campo: 'vagas', mensagem: `Carros lavados ao mesmo tempo: de ${VAGAS.min} a ${VAGAS.max}` })
  }
  for (const s of servicos) {
    if (s.ativo && numero(tempos[s.id] ?? '') === null) {
      lista.push({ campo: `servicos.${s.id}.duracao_min`, mensagem: `Informe o tempo da ${s.nome}` })
    }
  }
  return lista
}

/** Erros da API por campo do formulário: "vagas" ou o id do tipo de lavagem. */
function errosDaApi(erro: unknown): { vagas?: string; tempos: Record<number, string> } {
  const resultado: { vagas?: string; tempos: Record<number, string> } = { tempos: {} }
  if (!(erro instanceof ErroApi) || !Array.isArray(erro.detalhes)) return resultado
  for (const item of erro.detalhes as { campo?: unknown; mensagem?: unknown }[]) {
    if (typeof item.campo !== 'string' || typeof item.mensagem !== 'string') continue
    // "servicos.2.duracao_min" (pendência) ou "body.duracoes.2" (valor inválido no envio)
    const tipo = item.campo.match(/^servicos\.(\d+)\.duracao_min$/) ?? item.campo.match(/^body\.duracoes\.(\d+)$/)
    if (tipo) resultado.tempos[Number(tipo[1])] = item.mensagem
    else if (item.campo === 'body.vagas' || item.campo === 'vagas') resultado.vagas = item.mensagem
  }
  return resultado
}

// --- Seção "Tempo previsto" -----------------------------------------------------------------

type Envio = {
  vagas: number
  previsao_ativa: boolean
  /** Só os tempos que mudaram: {"<id do tipo>": minutos}. */
  duracoes: Record<string, number>
}

/** "Salvar" numa chamada só: vagas, interruptor e tempos entram numa transação (seção 8). */
function useSalvarTempoPrevisto() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (envio: Envio) => api.patch<Configuracoes>('/configuracoes', envio),
    onSuccess: (config) => queryClient.setQueryData(CHAVES.configuracoes, config),
    onSettled: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: ['servicos'] }),
        queryClient.invalidateQueries({ queryKey: CHAVES.configuracoes }),
        queryClient.invalidateQueries({ queryKey: CHAVES.fila }),
      ]),
  })
}

/**
 * Sair com alterações não salvas pergunta antes: navegação dentro do app (link "Abrir operação",
 * "Trocar senha" do menu) pelo `useBlocker`; o "Sair" do menu pela pergunta registrada em
 * `lib/saida.ts` (ele encerra a sessão antes de navegar); fechar ou recarregar a aba pelo
 * `beforeunload` do navegador (o texto da caixa é do próprio navegador).
 */
function useSaidaProtegida(alterado: boolean) {
  // O foco de antes da pergunta, para devolver em "Continuar editando" (o diálogo não tem gatilho).
  const focoAntes = useRef<HTMLElement | null>(null)
  const guardarFoco = useCallback(() => {
    focoAntes.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
  }, [])
  const bloqueio = useBlocker(({ currentLocation, nextLocation }) => {
    const bloquear =
      alterado && currentLocation.pathname !== nextLocation.pathname && nextLocation.pathname !== '/login'
    if (bloquear) guardarFoco()
    return bloquear
  })
  const [respondendo, setRespondendo] = useState<((sair: boolean) => void) | null>(null)
  const perguntando = bloqueio.state === 'blocked' || respondendo !== null

  useEffect(() => {
    if (!alterado) return
    const aoFechar = (evento: BeforeUnloadEvent) => evento.preventDefault()
    window.addEventListener('beforeunload', aoFechar)
    return () => window.removeEventListener('beforeunload', aoFechar)
  }, [alterado])

  useEffect(() => {
    registrarPerguntaDeSaida(
      alterado
        ? () => {
            guardarFoco()
            return new Promise<boolean>((resolver) => setRespondendo(() => resolver))
          }
        : null,
    )
    return () => registrarPerguntaDeSaida(null)
  }, [alterado, guardarFoco])

  const responder = useCallback(
    (sair: boolean) => {
      if (bloqueio.state === 'blocked') {
        if (sair) bloqueio.proceed()
        else bloqueio.reset()
      }
      respondendo?.(sair)
      setRespondendo(null)
    },
    [bloqueio, respondendo],
  )

  /** Ao fechar com "Continuar editando": o foco volta ao link ou item que a pessoa usou. */
  const devolverFoco = useCallback((evento: Event) => {
    const alvo = focoAntes.current
    focoAntes.current = null
    if (alvo?.isConnected) {
      evento.preventDefault()
      alvo.focus()
    }
  }, [])

  return { perguntando, responder, devolverFoco }
}

function SairSemSalvar({
  aberto,
  responder,
  devolverFoco,
}: {
  aberto: boolean
  responder: (sair: boolean) => void
  devolverFoco: (evento: Event) => void
}) {
  return (
    <AlertDialog open={aberto} onOpenChange={(abrir) => !abrir && responder(false)}>
      <AlertDialogContent
        onCloseAutoFocus={devolverFoco}
        className="data-[size=default]:max-w-[calc(100%-2rem)] data-[size=default]:sm:max-w-md"
      >
        <AlertDialogHeader className="place-items-start text-left">
          <AlertDialogTitle className="text-xl leading-snug font-bold">Sair sem salvar?</AlertDialogTitle>
          <AlertDialogDescription className="text-base">
            As mudanças em Tempo previsto ainda não foram salvas e vão se perder.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter className="flex-col">
          <AlertDialogCancel size="lg">Continuar editando</AlertDialogCancel>
          <Button variant="destructive" size="lg" onClick={() => responder(true)}>
            Sair sem salvar
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

function FormTempoPrevisto({ config, servicos }: { config: Configuracoes; servicos: Servico[] }) {
  const id = useId()
  const salvar = useSalvarTempoPrevisto()
  const [vagas, setVagas] = useState(String(config.vagas))
  const [tempos, setTempos] = useState<Record<number, string>>(() =>
    Object.fromEntries(servicos.map((s) => [s.id, s.duracao_min === null ? '' : String(s.duracao_min)])),
  )
  const [ligada, setLigada] = useState(config.previsao_ativa)
  const [erroVagas, setErroVagas] = useState<string | null>(null)
  const [errosTempo, setErrosTempo] = useState<Record<number, string | null>>({})
  const [erroGeral, setErroGeral] = useState<string | null>(null)
  const pressionouEnviar = useRef(false)

  const pendencias = pendenciasLocais(vagas, servicos, tempos)
  // O bloqueio só impede LIGAR. Ligado, um erro de digitação não "desliga" o interruptor: o campo
  // mostra o erro e o Salvar não envia (validação abaixo).
  const bloqueado = pendencias.length > 0 && !ligada
  const idMotivo = `${id}-motivo`
  const idDicaInterruptor = `${id}-interruptor-dica`
  const original = new Map(servicos.map((s) => [s.id, s.duracao_min]))
  const alterado =
    vagas !== String(config.vagas) ||
    ligada !== config.previsao_ativa ||
    servicos.some((s) => (tempos[s.id] ?? '') !== (s.duracao_min === null ? '' : String(s.duracao_min)))
  const saida = useSaidaProtegida(alterado && !salvar.isPending)

  function mudarTempo(servicoId: number, valor: string) {
    const limpo = valor.replace(/\D/g, '').slice(0, 3)
    setTempos((t) => ({ ...t, [servicoId]: limpo }))
    if (errosTempo[servicoId]) {
      setErrosTempo((e) => ({ ...e, [servicoId]: validarTempo(limpo, original.get(servicoId) != null) }))
    }
  }

  function aoSairDoTempo(servicoId: number) {
    if (pressionouEnviar.current) return
    const valor = tempos[servicoId] ?? ''
    const tinha = original.get(servicoId) != null
    if (valor || tinha) setErrosTempo((e) => ({ ...e, [servicoId]: validarTempo(valor, tinha) }))
  }

  function mudarInterruptor(valor: boolean) {
    // aria-disabled (e não disabled): continua focável, e o leitor de tela lê o motivo.
    if (bloqueado && valor) return
    setLigada(valor)
  }

  function focar(campo: 'vagas' | number) {
    document.getElementById(campo === 'vagas' ? `${id}-vagas` : `${id}-tempo-${campo}`)?.focus()
  }

  /** "vagas" ou "servicos.{id}.duracao_min" → o campo da tela. */
  function focarPendencia(campo: string) {
    const tipo = campo.match(/^servicos\.(\d+)\.duracao_min$/)
    focar(tipo ? Number(tipo[1]) : 'vagas')
  }

  function enviar(evento: FormEvent) {
    evento.preventDefault()
    pressionouEnviar.current = false
    if (salvar.isPending) return
    setErroGeral(null)
    const novoErroVagas = validarVagas(vagas)
    const novosErrosTempo = Object.fromEntries(
      servicos.map((s) => [s.id, validarTempo(tempos[s.id] ?? '', s.duracao_min !== null)]),
    ) as Record<number, string | null>
    setErroVagas(novoErroVagas)
    setErrosTempo(novosErrosTempo)
    const primeiroTipo = servicos.find((s) => novosErrosTempo[s.id])
    if (novoErroVagas) return focar('vagas')
    if (primeiroTipo) return focar(primeiroTipo.id)

    const duracoes: Record<string, number> = {}
    for (const s of servicos) {
      const minutos = numero(tempos[s.id] ?? '')
      if (minutos !== null && minutos !== original.get(s.id)) duracoes[String(s.id)] = minutos
    }

    salvar.mutateAsync({ vagas: Number(vagas), previsao_ativa: ligada, duracoes }).then(
      (salvo) => {
        setVagas(String(salvo.vagas))
        setLigada(salvo.previsao_ativa)
        toast('Configurações salvas')
      },
      (erro: unknown) => {
        const causa = erro
        const porCampo = errosDaApi(causa)
        if (porCampo.vagas) setErroVagas(porCampo.vagas)
        if (Object.keys(porCampo.tempos).length) setErrosTempo((e) => ({ ...e, ...porCampo.tempos }))
        const primeiro = porCampo.vagas ? 'vagas' : Object.keys(porCampo.tempos).map(Number)[0]
        if (primeiro !== undefined) focar(primeiro)
        if (causa instanceof ErroApi && causa.codigo === 'previsao_incompleta') {
          // O servidor diz que esses tipos estão sem tempo (outra pessoa mudou): a tela mostra igual.
          setTempos((t) => ({ ...t, ...Object.fromEntries(Object.keys(porCampo.tempos).map((k) => [k, ''])) }))
          setLigada(false)
          setErroGeral('Não deu para ligar o tempo previsto: preencha o que está marcado acima.')
        } else if (primeiro === undefined) {
          setErroGeral(mensagemAmigavel(causa))
        }
      },
    )
  }

  return (
    <form
      noValidate
      onSubmit={enviar}
      aria-labelledby={`${id}-titulo`}
      className="space-y-6 rounded-xl border bg-card p-4 shadow-sm sm:p-6"
    >
      <SairSemSalvar aberto={saida.perguntando} responder={saida.responder} devolverFoco={saida.devolverFoco} />
      <div>
        <h2 id={`${id}-titulo`} className="text-xl font-bold tracking-tight">
          Tempo previsto
        </h2>
        <p className="mt-1 text-muted-foreground">
          Com isso preenchido, o cliente vê quando o carro deve ficar pronto, e o operador vê a previsão de cada carro.
        </p>
      </div>

      <div className="max-w-xs">
        <Campo
          id={`${id}-vagas`}
          rotulo="Carros lavados ao mesmo tempo"
          inputMode="numeric"
          pattern="[0-9]*"
          enterKeyHint="next"
          autoComplete="off"
          className="numeros"
          dica={`De ${VAGAS.min} a ${VAGAS.max}. É também o limite do Iniciar lavagem.`}
          value={vagas}
          onChange={(e) => {
            const limpo = e.target.value.replace(/\D/g, '').slice(0, 2)
            setVagas(limpo)
            if (erroVagas) setErroVagas(validarVagas(limpo))
          }}
          onBlur={() => !pressionouEnviar.current && vagas && setErroVagas(validarVagas(vagas))}
          erro={erroVagas}
        />
      </div>

      <fieldset className="space-y-3">
        <legend className="text-base font-semibold">Tempo de cada tipo de lavagem</legend>
        <p id={`${id}-tempo-dica`} className="text-sm text-muted-foreground">
          Quanto leva, em média, do início ao fim. De {TEMPO.min} a {TEMPO.max} minutos.
        </p>
        <ul className="divide-y border-t">
          {servicos.map((s) => {
            const campo = `${id}-tempo-${s.id}`
            const erro = errosTempo[s.id]
            return (
              <li key={s.id} className="grid gap-2 py-3 sm:grid-cols-[1fr_11rem] sm:items-start sm:gap-4">
                <div className="pt-0.5">
                  <p className="font-semibold">{s.nome}</p>
                  {!s.ativo && (
                    <Badge variant="secondary" className="mt-1">
                      Inativo
                    </Badge>
                  )}
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor={campo} className="text-sm font-medium">
                    <span className="sr-only">{s.nome}: </span>Tempo (minutos)
                  </Label>
                  {/* A unidade dentro do campo (referência: "number input with unit"); o rótulo já diz "minutos". */}
                  <div className="relative">
                    <Input
                      id={campo}
                      inputMode="numeric"
                      pattern="[0-9]*"
                      autoComplete="off"
                      enterKeyHint="next"
                      value={tempos[s.id] ?? ''}
                      onChange={(e) => mudarTempo(s.id, e.target.value)}
                      onBlur={() => aoSairDoTempo(s.id)}
                      aria-invalid={erro ? true : undefined}
                      aria-describedby={erro ? `${id}-tempo-dica ${campo}-erro` : `${id}-tempo-dica`}
                      className="numeros pr-12"
                    />
                    <span
                      aria-hidden="true"
                      className="pointer-events-none absolute inset-y-0 right-3 flex items-center text-muted-foreground"
                    >
                      min
                    </span>
                  </div>
                  <p id={`${campo}-erro`} aria-live="polite" className="text-sm font-medium text-destructive empty:hidden">
                    {erro && (
                      <span className="flex items-start gap-1.5">
                        <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
                        {erro}
                      </span>
                    )}
                  </p>
                </div>
              </li>
            )
          })}
        </ul>
      </fieldset>

      <div className="space-y-2 border-t pt-5">
        <div className="flex items-start justify-between gap-4">
          <div className="space-y-1">
            <Label htmlFor={`${id}-interruptor`} className="text-base font-semibold">
              Mostrar tempo previsto para o cliente
            </Label>
            <p id={idDicaInterruptor} className="text-sm text-muted-foreground">
              Liga a previsão para o cliente e para o operador. É uma estimativa: a tela diz &quot;por volta
              de&quot; e arredonda para cima em 5 minutos.
            </p>
          </div>
          <Switch
            id={`${id}-interruptor`}
            checked={ligada}
            onCheckedChange={mudarInterruptor}
            aria-disabled={bloqueado || undefined}
            aria-describedby={bloqueado ? `${idDicaInterruptor} ${idMotivo}` : idDicaInterruptor}
            className={cn('mt-0.5', bloqueado && 'cursor-not-allowed opacity-50')}
          />
        </div>
        {bloqueado && (
          <div id={idMotivo} className="flex items-start gap-2 rounded-md bg-muted px-3 py-2 text-sm">
            <Info aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
            <div>
              <p className="font-medium">Para ligar, falta:</p>
              <ul className="mt-0.5 space-y-1">
                {pendencias.map((p) => (
                  <li key={p.campo} className="flex items-start gap-2">
                    <span aria-hidden="true" className="mt-2 size-1.5 shrink-0 rounded-full bg-current" />
                    <button
                      type="button"
                      onClick={() => focarPendencia(p.campo)}
                      className="text-left font-medium text-primary underline underline-offset-2 hover:no-underline"
                    >
                      {p.mensagem}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        )}
      </div>

      <div className="space-y-3">
        <ErroDoEnvio mensagem={erroGeral} />
        <p aria-live="polite" className="text-sm text-muted-foreground empty:hidden">
          {alterado && !salvar.isPending ? 'Há alterações ainda não salvas.' : ''}
        </p>
        <div className="sm:max-w-xs">
          <BotaoEnviar
            enviando={salvar.isPending}
            texto="Salvar"
            textoEnviando="Salvando…"
            aoPressionar={() => (pressionouEnviar.current = true)}
          />
        </div>
      </div>
    </form>
  )
}

function AbaConfiguracoes() {
  const config = useConfiguracoes()
  const servicos = useTodosOsServicos()

  if (config.isPending || servicos.isPending) {
    return (
      <Carregando rotulo="Carregando as configurações…">
        <Esqueleto className="h-96" />
      </Carregando>
    )
  }
  if (config.isError || servicos.isError) {
    return (
      <ErroAoCarregar
        mensagem={`Não deu para carregar as configurações. ${mensagemAmigavel(config.error ?? servicos.error)}`}
        aoTentarDeNovo={() => void Promise.all([config.refetch(), servicos.refetch()])}
        tentando={config.isFetching || servicos.isFetching}
      />
    )
  }
  // O formulário monta uma vez com o que veio do servidor; depois de salvar, ele mesmo se
  // atualiza com a resposta (recriar perderia os erros e o foco).
  return <FormTempoPrevisto config={config.data} servicos={servicos.data} />
}

function EmConstrucao() {
  return (
    <p className="flex items-center gap-2 rounded-lg border bg-card p-4 text-muted-foreground">
      <Construction aria-hidden="true" className="size-5 shrink-0" />
      Em construção
    </p>
  )
}

/**
 * /admin: painel do administrador. Nesta versão só a aba Configurações (tempo previsto); as
 * outras chegam no PR do painel (seção 18).
 */
export function Admin() {
  useTituloDaPagina('Painel do administrador')
  return (
    <section aria-labelledby="titulo-pagina" className="mx-auto max-w-painel">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 id="titulo-pagina" className="text-2xl font-bold tracking-tight">
          Painel do administrador
        </h1>
        <Button asChild variant="outline">
          <Link to="/operador">
            <Wrench aria-hidden="true" className="size-5" />
            Abrir operação
          </Link>
        </Button>
      </div>
      <Tabs defaultValue="configuracoes" className="mt-6">
        <TabsList className="h-auto w-full flex-wrap justify-start sm:w-fit">
          <TabsTrigger value="ao-vivo">Ao vivo</TabsTrigger>
          <TabsTrigger value="historico">Histórico</TabsTrigger>
          <TabsTrigger value="financas">Finanças</TabsTrigger>
          <TabsTrigger value="configuracoes">Configurações</TabsTrigger>
        </TabsList>
        <TabsContent value="ao-vivo" className="mt-4">
          <EmConstrucao />
        </TabsContent>
        <TabsContent value="historico" className="mt-4">
          <EmConstrucao />
        </TabsContent>
        <TabsContent value="financas" className="mt-4">
          <EmConstrucao />
        </TabsContent>
        <TabsContent
          value="configuracoes"
          forceMount
          className="mt-4 max-w-conteudo data-[state=inactive]:hidden"
        >
          <AbaConfiguracoes />
        </TabsContent>
      </Tabs>
    </section>
  )
}
