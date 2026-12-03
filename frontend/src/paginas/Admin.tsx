import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  CircleAlert,
  CircleCheck,
  Construction,
  FlaskConical,
  Info,
  MessageSquareText,
  TriangleAlert,
  Wrench,
} from 'lucide-react'
import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { Link, useBlocker, useSearchParams } from 'react-router'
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
  formatarPreco,
  mensagemAmigavel,
  useConfiguracoes,
  type Configuracoes,
  type Pendencia,
  type Servico,
  type TipoDeAviso,
} from '@/lib/agenda'
import {
  ehTipoPix,
  formatarChave,
  fraseDoPix,
  mascararChave,
  normalizarChave,
  TECLADO,
  TIPOS_PIX,
  validarChave,
  validarNomeDoPix,
  type TipoPix,
} from '@/lib/pix'
import { montarMensagem, usaVariavel } from '@/lib/mensagens'
import { registrarPerguntaDeSaida } from '@/lib/saida'
import { useTituloDaPagina } from '@/lib/titulo'
import { cn } from '@/lib/utils'
import { AbaFinancas } from '@/paginas/Financas'
import { AbaAoVivo } from '@/paginas/PainelAoVivo'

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
const PRIORIDADE = { min: 1, max: 10 }

function numero(texto: string): number | null {
  return /^\d+$/.test(texto.trim()) ? Number(texto.trim()) : null
}

function validarVagas(texto: string): string | null {
  const n = numero(texto)
  if (n === null || n < VAGAS.min || n > VAGAS.max) return `Informe um número de ${VAGAS.min} a ${VAGAS.max}`
  return null
}

function validarPrioridade(texto: string): string | null {
  const n = numero(texto)
  if (n === null || n < PRIORIDADE.min || n > PRIORIDADE.max) {
    return `Informe um número de ${PRIORIDADE.min} a ${PRIORIDADE.max}`
  }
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

type CampoPix = 'pix_tipo' | 'pix_chave' | 'pix_nome'
const CAMPOS_PIX: CampoPix[] = ['pix_tipo', 'pix_chave', 'pix_nome']

type ErrosDaApi = { vagas?: string; tempos: Record<number, string>; pix: Partial<Record<CampoPix, string>> }

/** Erros da API por campo do formulário: "vagas", o id do tipo de lavagem ou um campo do PIX. */
function errosDaApi(erro: unknown): ErrosDaApi {
  const resultado: ErrosDaApi = { tempos: {}, pix: {} }
  if (!(erro instanceof ErroApi) || !Array.isArray(erro.detalhes)) return resultado
  for (const item of erro.detalhes as { campo?: unknown; mensagem?: unknown }[]) {
    if (typeof item.campo !== 'string' || typeof item.mensagem !== 'string') continue
    // "servicos.2.duracao_min" (pendência) ou "body.duracoes.2" (valor inválido no envio)
    const tipo = item.campo.match(/^servicos\.(\d+)\.duracao_min$/) ?? item.campo.match(/^body\.duracoes\.(\d+)$/)
    const pix = item.campo.replace(/^body\./, '') as CampoPix
    if (tipo) resultado.tempos[Number(tipo[1])] = item.mensagem
    else if (CAMPOS_PIX.includes(pix)) resultado.pix[pix] = item.mensagem
    else if (item.campo === 'body.vagas' || item.campo === 'vagas') resultado.vagas = item.mensagem
  }
  return resultado
}

// --- Seção "Tempo previsto" -----------------------------------------------------------------

/** Cada cartão manda só o que é dele (a API muda só as chaves enviadas). */
type Envio = {
  vagas?: number
  /** O N da fila (seção 7): a cada N clientes novos, 1 que já veio. */
  prioridade_n?: number
  previsao_ativa?: boolean
  /** Só os tempos que mudaram: {"<id do tipo>": minutos}. */
  duracoes?: Record<string, number>
  /** O PIX só vai quando mudou; chave vazia tira o PIX das mensagens. */
  pix_tipo?: TipoPix | ''
  pix_chave?: string
  pix_nome?: string
  /** Os avisos por WhatsApp ligados; a lista substitui a anterior. */
  whatsapp_avisos?: TipoDeAviso[]
}

/**
 * PATCH /configuracoes de um cartão: "Salvar tempo previsto" (vagas, interruptor e tempos numa
 * transação, seção 8) ou "Salvar PIX" (seção 13). Um não leva os campos do outro.
 */
function useSalvarConfiguracoes() {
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
  oQue,
  responder,
  devolverFoco,
}: {
  aberto: boolean
  /** "Tempo previsto", "Pagamento por PIX" ou os dois. */
  oQue: string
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
            As mudanças em {oQue} ainda não foram salvas e vão se perder.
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

// --- Seção "Pagamento por PIX" (seção 13) ---------------------------------------------------

type PixSalvo = { tipo: TipoPix | ''; chave: string; nome: string }

function pixDe(config: Configuracoes): PixSalvo {
  const tipo = ehTipoPix(config.pix_tipo ?? '') ? (config.pix_tipo as TipoPix) : ''
  return { tipo, chave: tipo ? (config.pix_chave ?? '') : '', nome: tipo ? (config.pix_nome ?? '') : '' }
}

const DICA_DA_CHAVE: Record<TipoPix, string> = {
  celular: 'Com DDD, do jeito que está cadastrado no banco.',
  email: 'O e-mail cadastrado como chave no banco.',
  cpf_cnpj: 'Pode digitar só os números: a pontuação entra sozinha.',
  aleatoria: 'Cole a chave como aparece no app do banco.',
}

/** O estado do PIX dentro do formulário da aba: o mesmo "Salvar" envia tudo. */
function usePix(config: Configuracoes) {
  const [salvo, setSalvo] = useState(() => pixDe(config))
  const [tipo, setTipo] = useState<TipoPix | ''>(salvo.tipo)
  const [chave, setChave] = useState(() => formatarChave(salvo.tipo, salvo.chave))
  const [nome, setNome] = useState(salvo.nome)
  const [erros, setErros] = useState<Partial<Record<CampoPix, string | null>>>({})

  const chaveOk = tipo !== '' && validarChave(tipo, chave) === null
  const normalizada = tipo !== '' && chaveOk ? normalizarChave(tipo, chave) : chave.trim()
  const alterado =
    tipo !== salvo.tipo || (tipo !== '' && (normalizada !== salvo.chave || nome.trim() !== salvo.nome))
  const pronto = tipo !== '' && chaveOk && validarNomeDoPix(nome) === null

  return {
    tipo,
    chave,
    nome,
    erros,
    alterado,
    /** A frase que o cliente vai ler, quando a chave e o nome estão certos. */
    frase: (valor: string) => (pronto ? fraseDoPix(valor, tipo, normalizada, nome) : null),
    mudarTipo(novo: string) {
      const valor = ehTipoPix(novo) ? novo : ''
      setTipo(valor)
      // Outra máscara: a chave digitada para o tipo anterior não serve mais.
      setChave(valor === salvo.tipo ? formatarChave(salvo.tipo, salvo.chave) : '')
      if (valor === '') setNome(salvo.nome)
      setErros({})
    },
    mudarChave(texto: string) {
      const mascarada = mascararChave(tipo, texto)
      setChave(mascarada)
      if (erros.pix_chave) setErros((e) => ({ ...e, pix_chave: validarChave(tipo, mascarada) }))
    },
    mudarNome(texto: string) {
      setNome(texto)
      if (erros.pix_nome) setErros((e) => ({ ...e, pix_nome: validarNomeDoPix(texto) }))
    },
    conferir(campo: 'pix_chave' | 'pix_nome') {
      if (campo === 'pix_chave' && chave) setErros((e) => ({ ...e, pix_chave: validarChave(tipo, chave) }))
      if (campo === 'pix_nome' && nome) setErros((e) => ({ ...e, pix_nome: validarNomeDoPix(nome) }))
    },
    /** Confere tudo antes do envio; devolve o primeiro campo com erro. */
    validar(): CampoPix | undefined {
      if (tipo === '') {
        setErros({})
        return undefined
      }
      const novos = { pix_chave: validarChave(tipo, chave), pix_nome: validarNomeDoPix(nome) }
      setErros(novos)
      return novos.pix_chave ? 'pix_chave' : novos.pix_nome ? 'pix_nome' : undefined
    },
    envio(): Pick<Envio, 'pix_tipo' | 'pix_chave' | 'pix_nome'> {
      if (!alterado) return {}
      if (tipo === '') return { pix_tipo: '', pix_chave: '', pix_nome: '' }
      return { pix_tipo: tipo, pix_chave: normalizarChave(tipo, chave), pix_nome: nome.trim().replace(/\s+/g, ' ') }
    },
    aoSalvar(config: Configuracoes) {
      const novo = pixDe(config)
      setSalvo(novo)
      setTipo(novo.tipo)
      setChave(formatarChave(novo.tipo, novo.chave))
      setNome(novo.nome)
    },
    mostrarErros(daApi: Partial<Record<CampoPix, string>>) {
      if (Object.keys(daApi).length) setErros((e) => ({ ...e, ...daApi }))
    },
  }
}

type Pix = ReturnType<typeof usePix>

/** O texto que o cliente lê quando a lavagem começa, com valores de exemplo (prévia do admin). */
function exemploDaMensagem(modelo: string, pix: Pix, config: Configuracoes, exemplo: Servico | undefined) {
  const valor = exemplo ? formatarPreco(exemplo.preco_centavos) : 'R$ 30,00'
  return montarMensagem(modelo, {
    nome: 'Maria',
    placa: 'ABC1D23',
    modelo: 'Gol',
    tipo_lavagem: exemplo?.nome ?? 'Lavagem simples',
    valor,
    previsao: config.previsao_ativa ? 'Pronto por volta de 14:35.' : '',
    pix: pix.frase(valor) ?? '',
    // O link real leva o token do atendimento; na prévia, um exemplo com o mesmo formato.
    link: `${window.location.origin}/acompanhar/exemplo`,
  })
}

function PreviaDaMensagem({
  config,
  pix,
  exemplo,
}: {
  config: Configuracoes
  pix: Pix
  exemplo: Servico | undefined
}) {
  const modelo = config.modelo_iniciou
  if (!modelo) return null
  const semPix = !usaVariavel(modelo, 'pix')
  return (
    <figure className="space-y-2">
      <figcaption className="flex items-center gap-2 text-sm font-semibold">
        <MessageSquareText aria-hidden="true" className="size-4 text-muted-foreground" />
        Prévia: a mensagem de início, como o cliente vai ler
      </figcaption>
      {/* O mesmo balão do chat do cliente. */}
      <div className="max-w-[36rem] rounded-2xl rounded-tl-sm bg-muted px-4 py-3">
        <p className="text-sm font-semibold">Lava-jato</p>
        <p className="mt-1 break-words whitespace-pre-line">{exemploDaMensagem(modelo, pix, config, exemplo)}</p>
      </div>
      <p className="text-sm text-muted-foreground">
        Exemplo com a {exemplo?.nome ?? 'lavagem'} de uma cliente fictícia; na mensagem real entram os dados de cada
        lavagem.
        {pix.tipo !== '' && !semPix && !pix.frase('') && ' A frase do PIX entra quando a chave e o nome estiverem certos.'}
      </p>
      {semPix && pix.tipo !== '' && (
        <p className="flex items-start gap-2 rounded-lg bg-warning-soft px-3 py-2.5 text-sm font-medium text-warning">
          <TriangleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
          <span>
            O texto da mensagem de início não tem <code className="font-mono">{'{pix}'}</code>: a chave não vai aparecer
            para o cliente. Para mostrar, inclua <code className="font-mono">{'{pix}'}</code> no texto &quot;iniciou&quot;
            de config/mensagens-bot.json.
          </span>
        </p>
      )}
    </figure>
  )
}

/** Cartão "Pagamento por PIX", com o próprio "Salvar PIX": um erro no tempo previsto não o bloqueia. */
function FormPix({
  config,
  exemplo,
  aoMudarAlterado,
}: {
  config: Configuracoes
  exemplo: Servico | undefined
  aoMudarAlterado: (alterado: boolean) => void
}) {
  const id = useId()
  const salvar = useSalvarConfiguracoes()
  const pix = usePix(config)
  const pressionouEnviar = useRef(false)
  const [erroGeral, setErroGeral] = useState<string | null>(null)
  const idTipo = `${id}-pix_tipo`
  const erroTipo = pix.erros.pix_tipo
  const teclado = pix.tipo ? TECLADO[pix.tipo] : null
  const pendente = pix.alterado && !salvar.isPending

  useEffect(() => aoMudarAlterado(pendente), [pendente, aoMudarAlterado])

  function focar(campo: CampoPix) {
    document.getElementById(`${id}-${campo}`)?.focus()
  }

  function enviar(evento: FormEvent) {
    evento.preventDefault()
    pressionouEnviar.current = false
    if (salvar.isPending) return
    setErroGeral(null)
    const primeiro = pix.validar()
    if (primeiro) return focar(primeiro)
    const envio = pix.envio()
    if (!Object.keys(envio).length) {
      toast('O PIX já está salvo assim')
      return
    }
    salvar.mutateAsync(envio).then(
      (salvo) => {
        pix.aoSalvar(salvo)
        toast('PIX salvo')
      },
      (erro: unknown) => {
        const porCampo = errosDaApi(erro).pix
        pix.mostrarErros(porCampo)
        const campo = CAMPOS_PIX.find((c) => porCampo[c])
        if (campo) focar(campo)
        else setErroGeral(mensagemAmigavel(erro))
      },
    )
  }

  return (
    <form
      noValidate
      onSubmit={enviar}
      aria-labelledby={`${id}-titulo`}
      className="space-y-5 rounded-xl border bg-card p-4 shadow-sm sm:p-6"
    >
      <div>
        <h2 id={`${id}-titulo`} className="text-xl font-bold tracking-tight">
          Pagamento por PIX
        </h2>
        <p className="mt-1 text-muted-foreground">
          A chave vai na mensagem de início da lavagem, com o botão &quot;Copiar chave PIX&quot;. Sem chave, a
          mensagem sai sem o PIX.
        </p>
      </div>

      <div className="max-w-xs space-y-1.5">
        <Label htmlFor={idTipo} className="text-base font-semibold">
          Tipo da chave
        </Label>
        <select
          id={idTipo}
          value={pix.tipo}
          onChange={(e) => pix.mudarTipo(e.target.value)}
          aria-invalid={erroTipo ? true : undefined}
          aria-describedby={erroTipo ? `${idTipo}-erro` : undefined}
          className="h-11 w-full rounded-lg border border-input bg-card px-3 text-base focus-visible:border-ring focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring aria-invalid:border-destructive aria-invalid:ring-3 aria-invalid:ring-destructive/20"
        >
          <option value="">Sem PIX</option>
          {TIPOS_PIX.map((t) => (
            <option key={t.valor} value={t.valor}>
              {t.rotulo}
            </option>
          ))}
        </select>
        <p id={`${idTipo}-erro`} aria-live="polite" className="text-sm font-medium text-destructive empty:hidden">
          {erroTipo && (
            <span className="flex items-start gap-1.5">
              <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
              {erroTipo}
            </span>
          )}
        </p>
      </div>

      {pix.tipo && teclado && (
        <div className="grid gap-4 sm:grid-cols-2 sm:items-start">
          <Campo
            id={`${id}-pix_chave`}
            rotulo="Chave PIX"
            inputMode={teclado.inputMode}
            placeholder={teclado.placeholder}
            autoComplete="off"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            enterKeyHint="next"
            className={pix.tipo === 'email' ? undefined : 'numeros'}
            dica={DICA_DA_CHAVE[pix.tipo]}
            value={pix.chave}
            onChange={(e) => pix.mudarChave(e.target.value)}
            onBlur={() => !pressionouEnviar.current && pix.conferir('pix_chave')}
            erro={pix.erros.pix_chave}
          />
          <Campo
            id={`${id}-pix_nome`}
            rotulo="Nome de quem recebe"
            autoComplete="off"
            autoCapitalize="words"
            enterKeyHint="done"
            maxLength={80}
            dica="Como aparece no app do banco na hora de pagar."
            value={pix.nome}
            onChange={(e) => pix.mudarNome(e.target.value)}
            onBlur={() => !pressionouEnviar.current && pix.conferir('pix_nome')}
            erro={pix.erros.pix_nome}
          />
        </div>
      )}

      <PreviaDaMensagem config={config} pix={pix} exemplo={exemplo} />

      <div className="space-y-3 border-t pt-5">
        <ErroDoEnvio mensagem={erroGeral} />
        <p aria-live="polite" className="text-sm text-muted-foreground empty:hidden">
          {pendente ? 'Há alterações no PIX ainda não salvas.' : ''}
        </p>
        <div className="sm:max-w-xs">
          <BotaoEnviar
            enviando={salvar.isPending}
            texto="Salvar PIX"
            textoEnviando="Salvando…"
            aoPressionar={() => (pressionouEnviar.current = true)}
          />
        </div>
      </div>
    </form>
  )
}

/** Cartão "Tempo previsto", com o próprio "Salvar tempo previsto". */
function FormTempoPrevisto({
  config,
  servicos,
  aoMudarAlterado,
}: {
  config: Configuracoes
  servicos: Servico[]
  aoMudarAlterado: (alterado: boolean) => void
}) {
  const id = useId()
  const salvar = useSalvarConfiguracoes()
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
  const pendente = alterado && !salvar.isPending

  useEffect(() => aoMudarAlterado(pendente), [pendente, aoMudarAlterado])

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
        toast('Tempo previsto salvo')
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

      <div className="space-y-3 border-t pt-5">
        <ErroDoEnvio mensagem={erroGeral} />
        <p aria-live="polite" className="text-sm text-muted-foreground empty:hidden">
          {pendente ? 'Há alterações no tempo previsto ainda não salvas.' : ''}
        </p>
        <div className="sm:max-w-xs">
          <BotaoEnviar
            enviando={salvar.isPending}
            texto="Salvar tempo previsto"
            textoEnviando="Salvando…"
            aoPressionar={() => (pressionouEnviar.current = true)}
          />
        </div>
      </div>
    </form>
  )
}

// --- Seção "Prioridade da fila" -------------------------------------------------------------

/** "novo, novo, novo, antigo, novo…": a sequência que a fila segue com este N. */
function exemploDaPrioridade(n: number): string {
  return [...Array<string>(n).fill('novo'), 'antigo', 'novo…'].join(', ')
}

/**
 * O N da prioridade (seção 7): quem vem pela primeira vez passa na frente, mas a cada N novos
 * iniciados seguidos a vez é de quem já veio. Cartão próprio, com o seu "Salvar".
 */
function FormPrioridade({
  config,
  aoMudarAlterado,
}: {
  config: Configuracoes
  aoMudarAlterado: (alterado: boolean) => void
}) {
  const id = useId()
  const salvar = useSalvarConfiguracoes()
  const salvo = config.prioridade_n ?? 2
  const [valor, setValor] = useState(String(salvo))
  const [erro, setErro] = useState<string | null>(null)
  const [erroGeral, setErroGeral] = useState<string | null>(null)
  const pressionouEnviar = useRef(false)
  const pendente = valor !== String(salvo) && !salvar.isPending
  const n = validarPrioridade(valor) ? null : Number(valor)

  useEffect(() => aoMudarAlterado(pendente), [pendente, aoMudarAlterado])

  function enviar(evento: FormEvent) {
    evento.preventDefault()
    pressionouEnviar.current = false
    if (salvar.isPending) return
    setErroGeral(null)
    const problema = validarPrioridade(valor)
    setErro(problema)
    if (problema) return document.getElementById(`${id}-n`)?.focus()
    salvar.mutateAsync({ prioridade_n: Number(valor) }).then(
      (config) => {
        setValor(String(config.prioridade_n ?? valor))
        toast('Prioridade da fila salva')
      },
      (causa: unknown) => {
        const doCampo =
          causa instanceof ErroApi && Array.isArray(causa.detalhes)
            ? (causa.detalhes as { campo?: unknown; mensagem?: unknown }[]).find((d) => d.campo === 'body.prioridade_n')
            : undefined
        if (doCampo && typeof doCampo.mensagem === 'string') {
          setErro(`Informe um número de ${PRIORIDADE.min} a ${PRIORIDADE.max}`)
          document.getElementById(`${id}-n`)?.focus()
        } else {
          setErroGeral(`Não deu para salvar: ${mensagemAmigavel(causa)}`)
        }
      },
    )
  }

  return (
    <form
      noValidate
      onSubmit={enviar}
      aria-labelledby={`${id}-titulo`}
      className="space-y-5 rounded-xl border bg-card p-4 shadow-sm sm:p-6"
    >
      <div>
        <h2 id={`${id}-titulo`} className="text-xl font-bold tracking-tight">
          Prioridade da fila
        </h2>
        <p className="mt-1 text-muted-foreground">
          Quem vem pela primeira vez passa na frente, mas sem deixar quem já veio esperando para sempre.
        </p>
      </div>
      <div className="max-w-xs">
        <Campo
          id={`${id}-n`}
          rotulo="A cada N clientes novos, 1 cliente antigo"
          inputMode="numeric"
          pattern="[0-9]*"
          enterKeyHint="done"
          autoComplete="off"
          className="numeros"
          dica={`N de ${PRIORIDADE.min} a ${PRIORIDADE.max}. A contagem recomeça a cada dia.`}
          value={valor}
          onChange={(e) => {
            const limpo = e.target.value.replace(/\D/g, '').slice(0, 2)
            setValor(limpo)
            if (erro) setErro(validarPrioridade(limpo))
          }}
          onBlur={() => !pressionouEnviar.current && valor && setErro(validarPrioridade(valor))}
          erro={erro}
        />
      </div>
      <p className="flex items-start gap-2 rounded-md bg-muted px-3 py-2 text-sm">
        <Info aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
        <span>
          {n === null ? (
            'Exemplo: com N = 3, a fila chama novo, novo, novo, antigo… (se houver um antigo esperando).'
          ) : (
            <>
              Com N = <span className="numeros font-semibold">{n}</span>, a fila chama {exemploDaPrioridade(n)} (se
              houver um antigo esperando).
            </>
          )}
        </span>
      </p>
      <div className="space-y-3 border-t pt-5">
        <ErroDoEnvio mensagem={erroGeral} />
        <p aria-live="polite" className="text-sm text-muted-foreground empty:hidden">
          {pendente ? 'Há alterações na prioridade da fila ainda não salvas.' : ''}
        </p>
        <div className="sm:max-w-xs">
          <BotaoEnviar
            enviando={salvar.isPending}
            texto="Salvar prioridade"
            textoEnviando="Salvando…"
            aoPressionar={() => (pressionouEnviar.current = true)}
          />
        </div>
      </div>
    </form>
  )
}

// --- Seção "Avisos por WhatsApp" ------------------------------------------------------------

const AVISOS: { tipo: TipoDeAviso; nome: string; dica: string }[] = [
  { tipo: 'iniciou', nome: 'Início da lavagem', dica: 'Quando o operador toca em Iniciar lavagem. Leva a chave PIX e o link de acompanhamento.' },
  { tipo: 'concluiu', nome: 'Lavagem concluída', dica: 'Quando o operador toca em Concluir: o carro está pronto para retirada.' },
  { tipo: 'entrega', nome: 'Agradecimento na entrega', dica: 'Quando o carro é entregue. Vem desligado: ligue se quiser agradecer também pelo WhatsApp.' },
]

/**
 * Os três avisos por WhatsApp (seção 12) e o modo do envio. Cada interruptor salva na hora (sem
 * botão "Salvar"): é uma escolha só, que vale para os próximos avisos e se desfaz no mesmo toque.
 * Erro no salvar volta o interruptor e diz o motivo.
 */
function CartaoWhatsApp({ config }: { config: Configuracoes }) {
  const id = useId()
  const salvar = useSalvarConfiguracoes()
  const [ligados, setLigados] = useState<TipoDeAviso[]>(config.whatsapp_avisos ?? [])
  const [salvando, setSalvando] = useState<TipoDeAviso | null>(null)
  const real = config.whatsapp_modo === 'cloud_api'

  function mudar(tipo: TipoDeAviso, ligar: boolean, nome: string) {
    if (salvando) return
    const antes = ligados
    const depois = AVISOS.map((a) => a.tipo).filter((t) => (t === tipo ? ligar : antes.includes(t)))
    setLigados(depois)
    setSalvando(tipo)
    salvar
      .mutateAsync({ whatsapp_avisos: depois })
      .then(
        (salvo) => {
          setLigados(salvo.whatsapp_avisos ?? depois)
          toast(`Aviso "${nome}" ${ligar ? 'ligado' : 'desligado'}`)
        },
        (erro: unknown) => {
          setLigados(antes)
          toast.error(`Não deu para salvar: ${mensagemAmigavel(erro)}`)
        },
      )
      .finally(() => setSalvando(null))
  }

  return (
    <section aria-labelledby={`${id}-titulo`} className="space-y-5 rounded-xl border bg-card p-4 shadow-sm sm:p-6">
      <div className="space-y-3">
        <div>
          <h2 id={`${id}-titulo`} className="text-xl font-bold tracking-tight">
            Avisos por WhatsApp
          </h2>
          <p className="mt-1 text-muted-foreground">
            Só chegam para quem autorizou avisos pelo WhatsApp e tem celular cadastrado.
          </p>
        </div>
        {/* O modo vem do servidor (WHATSAPP_ATIVO): ícone + texto, nunca só a cor. */}
        {real ? (
          <p className="flex items-start gap-2 rounded-lg bg-success-soft px-3 py-2.5 text-success">
            <CircleCheck aria-hidden="true" className="mt-0.5 size-5 shrink-0" />
            <span>
              <span className="font-semibold">WhatsApp: conectado.</span> Os avisos saem sozinhos pela conta
              oficial do lava-jato.
            </span>
          </p>
        ) : (
          <p className="flex items-start gap-2 rounded-lg bg-warning-soft px-3 py-2.5 text-warning">
            <FlaskConical aria-hidden="true" className="mt-0.5 size-5 shrink-0" />
            <span>
              <span className="font-semibold">WhatsApp: modo teste (console).</span> Nada é enviado sozinho: o
              operador manda cada aviso pelo botão &quot;Enviar pelo WhatsApp&quot; do carro. O envio automático
              exige a verificação da empresa na Meta.
            </span>
          </p>
        )}
      </div>
      <ul className="divide-y border-t">
        {AVISOS.map(({ tipo, nome, dica }) => {
          const campo = `${id}-${tipo}`
          const ocupado = salvando === tipo
          return (
            <li key={tipo} className="flex items-start justify-between gap-4 py-4 last:pb-0">
              <div className="space-y-1">
                <Label htmlFor={campo} className="text-base font-semibold">
                  {nome}
                </Label>
                <p id={`${campo}-dica`} className="text-sm text-muted-foreground">
                  {dica}
                </p>
              </div>
              <Switch
                id={campo}
                checked={ligados.includes(tipo)}
                onCheckedChange={(valor) => mudar(tipo, valor, nome)}
                aria-describedby={`${campo}-dica`}
                aria-busy={ocupado || undefined}
                aria-disabled={salvando !== null || undefined}
                className={cn('mt-0.5', salvando !== null && 'cursor-wait')}
              />
            </li>
          )
        })}
      </ul>
    </section>
  )
}

function AbaConfiguracoes() {
  const config = useConfiguracoes()
  const servicos = useTodosOsServicos()
  // Cada cartão tem o seu "Salvar"; sair da tela pergunta se qualquer um deles tiver mudança.
  const [tempoAlterado, setTempoAlterado] = useState(false)
  const [pixAlterado, setPixAlterado] = useState(false)
  const [prioridadeAlterada, setPrioridadeAlterada] = useState(false)
  const saida = useSaidaProtegida(tempoAlterado || pixAlterado || prioridadeAlterada)
  const oQue = [
    prioridadeAlterada && 'Prioridade da fila',
    tempoAlterado && 'Tempo previsto',
    pixAlterado && 'Pagamento por PIX',
  ]
    .filter(Boolean)
    .join(', ')
    .replace(/, ([^,]*)$/, ' e $1')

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
  // Os formulários montam uma vez com o que veio do servidor; depois de salvar, cada um se
  // atualiza com a resposta (recriar perderia os erros e o foco).
  return (
    <div className="space-y-6">
      <SairSemSalvar
        aberto={saida.perguntando}
        oQue={oQue || 'Configurações'}
        responder={saida.responder}
        devolverFoco={saida.devolverFoco}
      />
      <FormTempoPrevisto config={config.data} servicos={servicos.data} aoMudarAlterado={setTempoAlterado} />
      <FormPrioridade config={config.data} aoMudarAlterado={setPrioridadeAlterada} />
      <FormPix config={config.data} exemplo={servicos.data.find((s) => s.ativo)} aoMudarAlterado={setPixAlterado} />
      <CartaoWhatsApp config={config.data} />
    </div>
  )
}

function EmConstrucao() {
  return (
    <p className="flex items-center gap-2 rounded-lg border bg-card p-4 text-muted-foreground">
      <Construction aria-hidden="true" className="size-5 shrink-0" />
      Em construção
    </p>
  )
}

const ABAS = ['ao-vivo', 'historico', 'financas', 'configuracoes'] as const
type AbaDoAdmin = (typeof ABAS)[number]

function ehAba(valor: string | null): valor is AbaDoAdmin {
  return (ABAS as readonly (string | null)[]).includes(valor)
}

/**
 * /admin: painel do administrador, com a aba aberta na URL (`/admin?aba=ao-vivo`): recarregar ou
 * mandar o link abre a mesma aba. Sem `aba` (ou com uma que não existe), Configurações.
 */
export function Admin() {
  useTituloDaPagina('Painel do administrador')
  const [parametros, setParametros] = useSearchParams()
  const pedida = parametros.get('aba')
  const aba: AbaDoAdmin = ehAba(pedida) ? pedida : 'configuracoes'

  function trocarAba(nova: string) {
    if (ehAba(nova)) setParametros(nova === 'configuracoes' ? {} : { aba: nova }, { replace: true })
  }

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
      <Tabs value={aba} onValueChange={trocarAba} className="mt-6">
        <TabsList className="h-auto w-full flex-wrap justify-start sm:w-fit">
          <TabsTrigger value="ao-vivo">Ao vivo</TabsTrigger>
          <TabsTrigger value="historico">Histórico</TabsTrigger>
          <TabsTrigger value="financas">Finanças</TabsTrigger>
          <TabsTrigger value="configuracoes">Configurações</TabsTrigger>
        </TabsList>
        <TabsContent value="ao-vivo" className="mt-4">
          <AbaAoVivo />
        </TabsContent>
        <TabsContent value="historico" className="mt-4">
          <EmConstrucao />
        </TabsContent>
        <TabsContent value="financas" className="mt-4">
          <AbaFinancas />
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
