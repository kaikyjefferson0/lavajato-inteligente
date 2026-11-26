import { CircleAlert, LoaderCircle } from 'lucide-react'
import { useId, useRef, useState, type FormEvent } from 'react'
import { Navigate, useNavigate } from 'react-router'
import { Campo, CampoSenha } from '@/components/formulario/Campo'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { ErroApi, mensagemDeErro } from '@/lib/api'
import {
  DESTINO_POR_PAPEL,
  errosDeCampo,
  useCriarConta,
  useEntrar,
  useUsuarioAtual,
} from '@/lib/auth'
import {
  digitosDoCelular,
  mascararCelular,
  validarCelular,
  validarEmail,
  validarNome,
  validarSenha,
} from '@/lib/validacao'

type Erros<C extends string> = Partial<Record<C, string | null>>

/** Erro da API numa linha, perto do botão. role=alert: anunciado assim que aparece. */
function ErroDoEnvio({ mensagem }: { mensagem: string | null }) {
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
  /** Avisa que o envio começou (antes do blur do campo), para o erro do blur não mover o botão. */
  aoPressionar: () => void
}

function BotaoEnviar({ enviando, texto, textoEnviando, aoPressionar }: PropsBotao) {
  return (
    <Button
      type="submit"
      size="lg"
      className="w-full"
      disabled={enviando}
      onPointerDown={aoPressionar}
    >
      {enviando && <LoaderCircle aria-hidden="true" className="size-5 motion-safe:animate-spin" />}
      {enviando ? textoEnviando : texto}
    </Button>
  )
}

/** Foca o primeiro campo com erro, na ordem do formulário (ids `${prefixo}-${campo}`). */
function focarPrimeiroErro<C extends string>(prefixo: string, ordem: readonly C[], erros: Erros<C>) {
  const primeiro = ordem.find((campo) => erros[campo])
  if (primeiro) document.getElementById(`${prefixo}-${primeiro}`)?.focus()
}

function FormEntrar() {
  const id = useId()
  const navegar = useNavigate()
  const entrar = useEntrar()
  const [email, setEmail] = useState('')
  const [senha, setSenha] = useState('')
  const [erros, setErros] = useState<Erros<'email' | 'senha'>>({})
  const pressionouEnviar = useRef(false)

  function validar() {
    return { email: validarEmail(email), senha: senha ? null : 'Informe a senha' }
  }

  function enviar(evento: FormEvent) {
    evento.preventDefault()
    pressionouEnviar.current = false
    const novos = validar()
    setErros(novos)
    if (novos.email || novos.senha) {
      focarPrimeiroErro(id, ['email', 'senha'] as const, novos)
      return
    }
    entrar.mutate(
      { email: email.trim(), senha },
      { onSuccess: (sessao) => void navegar(sessao.destino, { replace: true }) },
    )
  }

  return (
    <form noValidate onSubmit={enviar} className="space-y-5">
      <Campo
        id={`${id}-email`}
        rotulo="E-mail"
        type="email"
        inputMode="email"
        autoComplete="email"
        autoCapitalize="none"
        spellCheck={false}
        value={email}
        onChange={(e) => setEmail(e.target.value)}
        onBlur={() => {
          if (email && !pressionouEnviar.current) {
            setErros((x) => ({ ...x, email: validarEmail(email) }))
          }
        }}
        erro={erros.email}
      />
      <CampoSenha
        id={`${id}-senha`}
        rotulo="Senha"
        autoComplete="current-password"
        value={senha}
        onChange={(e) => setSenha(e.target.value)}
        erro={erros.senha}
      />
      <div className="space-y-3 pt-1">
        <ErroDoEnvio mensagem={entrar.isError ? mensagemDeErro(entrar.error) : null} />
        <BotaoEnviar
          enviando={entrar.isPending}
          texto="Entrar"
          textoEnviando="Entrando…"
          aoPressionar={() => (pressionouEnviar.current = true)}
        />
      </div>
    </form>
  )
}

const CAMPOS_CADASTRO = ['nome', 'email', 'celular', 'senha'] as const
type CampoCadastro = (typeof CAMPOS_CADASTRO)[number]

const VALIDADORES: Record<CampoCadastro, (valor: string) => string | null> = {
  nome: validarNome,
  email: validarEmail,
  celular: validarCelular,
  senha: validarSenha,
}

function FormCriarConta() {
  const id = useId()
  const navegar = useNavigate()
  const criar = useCriarConta()
  const [valores, setValores] = useState<Record<CampoCadastro, string>>({
    nome: '',
    email: '',
    celular: '',
    senha: '',
  })
  const [consentimento, setConsentimento] = useState(true)
  const [erros, setErros] = useState<Erros<CampoCadastro>>({})
  // Tocar em "Criar conta" tira o foco do campo antes do clique. Se o erro do blur
  // aparecesse aí, o botão desceria e o toque cairia no vazio: o envio valida tudo.
  const pressionouEnviar = useRef(false)

  function mudar(campo: CampoCadastro, valor: string) {
    setValores((v) => ({ ...v, [campo]: valor }))
    // Depois de mostrar um erro, ele some assim que o valor fica certo.
    if (erros[campo]) setErros((x) => ({ ...x, [campo]: VALIDADORES[campo](valor) }))
  }

  function aoSair(campo: CampoCadastro) {
    if (pressionouEnviar.current) return
    if (valores[campo]) setErros((x) => ({ ...x, [campo]: VALIDADORES[campo](valores[campo]) }))
  }

  function enviar(evento: FormEvent) {
    evento.preventDefault()
    pressionouEnviar.current = false
    const novos = Object.fromEntries(
      CAMPOS_CADASTRO.map((campo) => [campo, VALIDADORES[campo](valores[campo])]),
    ) as Erros<CampoCadastro>
    setErros(novos)
    if (CAMPOS_CADASTRO.some((campo) => novos[campo])) {
      focarPrimeiroErro(id, CAMPOS_CADASTRO, novos)
      return
    }
    criar.mutate(
      {
        nome: valores.nome.trim(),
        email: valores.email.trim(),
        celular: digitosDoCelular(valores.celular),
        senha: valores.senha,
        whatsapp_consentimento: consentimento,
      },
      {
        onSuccess: (sessao) => void navegar(sessao.destino, { replace: true }),
        onError: (erro) => {
          // Erro de um campo (422 ou e-mail em uso) aparece no próprio campo.
          const doServidor: Erros<CampoCadastro> = errosDeCampo(erro)
          if (erro instanceof ErroApi && erro.codigo === 'email_em_uso') {
            doServidor.email = erro.message
          }
          if (Object.keys(doServidor).length > 0) {
            setErros((x) => ({ ...x, ...doServidor }))
            focarPrimeiroErro(id, CAMPOS_CADASTRO, doServidor)
          }
        },
      },
    )
  }

  const erroGeral =
    criar.isError && Object.keys(errosDeCampo(criar.error)).length === 0
      ? criar.error instanceof ErroApi && criar.error.codigo === 'email_em_uso'
        ? null
        : mensagemDeErro(criar.error)
      : null

  return (
    <form noValidate onSubmit={enviar} className="space-y-5">
      <Campo
        id={`${id}-nome`}
        rotulo="Nome"
        autoComplete="name"
        autoCapitalize="words"
        value={valores.nome}
        onChange={(e) => mudar('nome', e.target.value)}
        onBlur={() => aoSair('nome')}
        erro={erros.nome}
      />
      <Campo
        id={`${id}-email`}
        rotulo="E-mail"
        type="email"
        inputMode="email"
        autoComplete="email"
        autoCapitalize="none"
        spellCheck={false}
        value={valores.email}
        onChange={(e) => mudar('email', e.target.value)}
        onBlur={() => aoSair('email')}
        erro={erros.email}
      />
      <Campo
        id={`${id}-celular`}
        rotulo="Celular com DDD"
        type="tel"
        inputMode="numeric"
        autoComplete="tel-national"
        placeholder="(81) 99999-9999"
        value={valores.celular}
        onChange={(e) => mudar('celular', mascararCelular(e.target.value))}
        onBlur={() => aoSair('celular')}
        erro={erros.celular}
      />
      <CampoSenha
        id={`${id}-senha`}
        rotulo="Senha"
        autoComplete="new-password"
        dica="Mínimo de 8 caracteres, com letra e número."
        value={valores.senha}
        onChange={(e) => mudar('senha', e.target.value)}
        onBlur={() => aoSair('senha')}
        erro={erros.senha}
      />
      <div className="flex items-start gap-3">
        {/* A linha inteira é o alvo de toque (≥ 44px): o rótulo também marca e desmarca. */}
        <div className="flex min-h-toque items-center">
          <Checkbox
            id={`${id}-whatsapp`}
            checked={consentimento}
            onCheckedChange={(marcado) => setConsentimento(marcado === true)}
          />
        </div>
        <Label
          htmlFor={`${id}-whatsapp`}
          className="min-h-toque flex-1 py-3 text-base leading-snug font-normal"
        >
          Quero receber avisos da minha lavagem pelo WhatsApp
        </Label>
      </div>
      <div className="space-y-3 pt-1">
        <ErroDoEnvio mensagem={erroGeral} />
        <BotaoEnviar
          enviando={criar.isPending}
          texto="Criar conta"
          textoEnviando="Criando conta…"
          aoPressionar={() => (pressionouEnviar.current = true)}
        />
      </div>
    </form>
  )
}

/** /login: abas Entrar e Criar conta. Quem já está logado vai direto para a sua tela. */
export function Login() {
  const usuario = useUsuarioAtual()

  if (usuario.data) {
    return <Navigate to={DESTINO_POR_PAPEL[usuario.data.papel]} replace />
  }

  return (
    <section aria-labelledby="titulo-pagina" className="mx-auto max-w-md">
      <h1 id="titulo-pagina" className="text-2xl font-bold tracking-tight">
        Acesse sua conta
      </h1>
      <p className="mt-1 text-muted-foreground">Agende a lavagem e acompanhe a fila pelo celular.</p>
      <Tabs defaultValue="entrar" className="mt-6">
        <TabsList className="w-full">
          <TabsTrigger value="entrar">Entrar</TabsTrigger>
          <TabsTrigger value="criar">Criar conta</TabsTrigger>
        </TabsList>
        <div className="mt-2 rounded-xl border bg-card p-4 shadow-sm sm:p-6">
          <TabsContent value="entrar">
            <FormEntrar />
          </TabsContent>
          <TabsContent value="criar">
            <FormCriarConta />
          </TabsContent>
        </div>
      </Tabs>
    </section>
  )
}
