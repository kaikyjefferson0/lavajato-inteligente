import { BellRing, CalendarCheck, ListOrdered, LogIn } from 'lucide-react'
import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { Navigate, useNavigate, useSearchParams } from 'react-router'
import { AvisoDaDemo } from '@/components/demo/AvisoDaDemo'
import { Campo, CampoSenha } from '@/components/formulario/Campo'
import { BotaoEnviar, ErroDoEnvio } from '@/components/formulario/Envio'
import { RegrasDaSenha } from '@/components/formulario/RegrasDaSenha'
import { TelaDeAcesso } from '@/components/layout/TelaDeAcesso'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { ErroApi, mensagemDeErro } from '@/lib/api'
import {
  destinoDoUsuario,
  errosDeCampo,
  useCriarConta,
  useEntrar,
  useUsuarioAtual,
} from '@/lib/auth'
import { focarPrimeiroErro, type Erros } from '@/lib/formulario'
import { useTituloDaPagina } from '@/lib/titulo'
import {
  digitosDoCelular,
  mascararCelular,
  validarCelular,
  validarEmail,
  validarNome,
  validarSenha,
} from '@/lib/validacao'

type Aba = 'entrar' | 'criar'

/** Em tela larga, a coluna do texto diz o que o app faz (no celular, o formulário vem primeiro). */
function Destaques() {
  const itens = [
    { icone: CalendarCheck, titulo: 'Escolha o dia e o horário', texto: 'Veja as vagas livres e marque em poucos toques.' },
    { icone: ListOrdered, titulo: 'Acompanhe a fila', texto: 'Saiba quando o seu carro entra na lavagem.' },
    { icone: BellRing, titulo: 'Aviso de pronto', texto: 'Se quiser, avisamos pelo WhatsApp.' },
  ]
  return (
    <ul className="space-y-5">
      {itens.map(({ icone: Icone, titulo, texto }) => (
        <li key={titulo} className="flex items-start gap-3">
          <span aria-hidden="true" className="grid size-10 shrink-0 place-items-center rounded-lg bg-accent text-accent-foreground">
            <Icone className="size-5" />
          </span>
          <span>
            <span className="block font-semibold">{titulo}</span>
            <span className="block text-muted-foreground">{texto}</span>
          </span>
        </li>
      ))}
    </ul>
  )
}

/** Foco automático só em tela larga: no celular, o teclado abriria sozinho e cobriria a tela. */
const TELA_LARGA = '(min-width: 768px)'

function telaLarga(): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia(TELA_LARGA).matches
}

const TEXTOS: Record<Aba, { titulo: string; subtitulo: string }> = {
  entrar: {
    titulo: 'Acesse sua conta',
    subtitulo: 'Agende a lavagem e acompanhe a fila pelo celular.',
  },
  criar: {
    titulo: 'Crie sua conta',
    subtitulo: 'Leva um minuto. Depois é só escolher o dia e o horário da lavagem.',
  },
}

function FormEntrar({ emailInicial }: { emailInicial: string }) {
  const id = useId()
  const navegar = useNavigate()
  const entrar = useEntrar()
  const [email, setEmail] = useState(emailInicial)
  const [senha, setSenha] = useState('')
  const [erros, setErros] = useState<Erros<'email' | 'senha'>>({})
  const pressionouEnviar = useRef(false)

  // Ao abrir a tela em tela larga, o e-mail já recebe o foco (com e-mail vindo de
  // "Entrar com este e-mail", o foco vai para a senha, pelo autoFocus do campo).
  // Dois quadros de espera: o LayoutBase também move o foco (para o título) ao trocar de tela,
  // e aqui o campo precisa ganhar depois dele.
  useEffect(() => {
    if (emailInicial || !telaLarga()) return
    let segundo = 0
    const primeiro = requestAnimationFrame(() => {
      segundo = requestAnimationFrame(() => document.getElementById(`${id}-email`)?.focus())
    })
    return () => {
      cancelAnimationFrame(primeiro)
      cancelAnimationFrame(segundo)
    }
  }, [emailInicial, id])

  function enviar(evento: FormEvent) {
    evento.preventDefault()
    pressionouEnviar.current = false
    if (entrar.isPending) return
    const novos = { email: validarEmail(email), senha: senha ? null : 'Informe a senha' }
    setErros(novos)
    if (novos.email || novos.senha) {
      focarPrimeiroErro(id, ['email', 'senha'] as const, novos)
      return
    }
    entrar.mutate(
      { email: email.trim(), senha },
      { onSuccess: (sessao) => void navegar(destinoDoUsuario(sessao.usuario), { replace: true }) },
    )
  }

  return (
    <form noValidate onSubmit={enviar} className="space-y-5">
      <Campo
        id={`${id}-email`}
        rotulo="E-mail"
        type="email"
        inputMode="email"
        autoComplete="username"
        autoCapitalize="none"
        spellCheck={false}
        enterKeyHint="next"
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
        enterKeyHint="go"
        // Veio de "Entrar com este e-mail": o e-mail já está certo, falta só a senha.
        autoFocus={Boolean(emailInicial)}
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
        <p className="text-sm text-muted-foreground">
          Esqueceu a senha? Peça ao lava-jato para redefinir: você recebe uma senha provisória
          e cria a sua no próximo acesso.
        </p>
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

function FormCriarConta({ aoEntrarComEmail }: { aoEntrarComEmail: (email: string) => void }) {
  const id = useId()
  const navegar = useNavigate()
  const criar = useCriarConta()
  const [valores, setValores] = useState<Record<CampoCadastro, string>>({
    nome: '',
    email: '',
    celular: '',
    senha: '',
  })
  // Consentimento é sempre uma ação explícita do cliente (LGPD e opt-in da Meta): começa desmarcado.
  const [consentimento, setConsentimento] = useState(false)
  const [erros, setErros] = useState<Erros<CampoCadastro>>({})
  // E-mail que a API disse já ter conta: oferece entrar com ele em vez de um beco sem saída.
  const [emailJaCadastrado, setEmailJaCadastrado] = useState<string | null>(null)
  // Tocar em "Criar conta" tira o foco do campo antes do clique. Se o erro do blur
  // aparecesse aí, o botão desceria e o toque cairia no vazio: o envio valida tudo.
  const pressionouEnviar = useRef(false)

  function mudar(campo: CampoCadastro, valor: string) {
    setValores((v) => ({ ...v, [campo]: valor }))
    if (campo === 'email') setEmailJaCadastrado(null)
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
    if (criar.isPending) return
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
        onSuccess: (sessao) => void navegar(destinoDoUsuario(sessao.usuario), { replace: true }),
        onError: (erro) => {
          // Erro de um campo (422 ou e-mail em uso) aparece no próprio campo.
          const doServidor: Erros<CampoCadastro> = errosDeCampo(erro)
          if (erro instanceof ErroApi && erro.codigo === 'email_em_uso') {
            doServidor.email = erro.message
            setEmailJaCadastrado(valores.email.trim())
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
        enterKeyHint="next"
        value={valores.nome}
        onChange={(e) => mudar('nome', e.target.value)}
        onBlur={() => aoSair('nome')}
        erro={erros.nome}
      />
      <div className="space-y-2">
        <Campo
          id={`${id}-email`}
          rotulo="E-mail"
          type="email"
          inputMode="email"
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          enterKeyHint="next"
          value={valores.email}
          onChange={(e) => mudar('email', e.target.value)}
          onBlur={() => aoSair('email')}
          erro={erros.email}
        />
        {emailJaCadastrado && (
          <Button
            type="button"
            variant="outline"
            className="w-full"
            onClick={() => aoEntrarComEmail(emailJaCadastrado)}
          >
            <LogIn aria-hidden="true" className="size-5" />
            Entrar com este e-mail
          </Button>
        )}
      </div>
      <Campo
        id={`${id}-celular`}
        rotulo="Celular"
        type="tel"
        inputMode="tel"
        autoComplete="tel-national"
        enterKeyHint="next"
        dica="Com DDD. Exemplo: (81) 99999-9999"
        value={valores.celular}
        onChange={(e) => mudar('celular', mascararCelular(e.target.value))}
        onBlur={() => aoSair('celular')}
        erro={erros.celular}
      />
      <CampoSenha
        id={`${id}-senha`}
        rotulo="Senha"
        autoComplete="new-password"
        enterKeyHint="done"
        dica={<RegrasDaSenha senha={valores.senha} />}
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
            aria-describedby={`${id}-whatsapp-dica`}
          />
        </div>
        <div className="flex-1">
          <Label
            htmlFor={`${id}-whatsapp`}
            className="min-h-toque pt-3 pb-1 text-base leading-snug font-normal"
          >
            Quero receber avisos da minha lavagem pelo WhatsApp
          </Label>
          <p id={`${id}-whatsapp-dica`} className="text-sm text-muted-foreground">
            Você pode mudar isso quando quiser no seu perfil.
          </p>
        </div>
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

/**
 * /login: abas Entrar e Criar conta, com URL própria (`?aba=criar`) para dar para mandar o link
 * do cadastro. Quem já está logado vai direto para a sua tela.
 */
export function Login() {
  const usuario = useUsuarioAtual()
  const [parametros, setParametros] = useSearchParams()
  const aba: Aba = parametros.get('aba') === 'criar' ? 'criar' : 'entrar'
  const [emailParaEntrar, setEmailParaEntrar] = useState('')
  useTituloDaPagina(aba === 'criar' ? 'Criar conta' : 'Entrar')

  if (usuario.data) {
    return <Navigate to={destinoDoUsuario(usuario.data)} replace />
  }

  function trocarAba(nova: string) {
    setParametros(nova === 'criar' ? { aba: 'criar' } : {}, { replace: true })
  }

  return (
    <TelaDeAcesso
      titulo={TEXTOS[aba].titulo}
      apoio={<p>{TEXTOS[aba].subtitulo}</p>}
      destaques={<Destaques />}
    >
      <AvisoDaDemo />
      <Tabs value={aba} onValueChange={trocarAba}>
        <TabsList className="w-full">
          <TabsTrigger value="entrar">Entrar</TabsTrigger>
          <TabsTrigger value="criar">Criar conta</TabsTrigger>
        </TabsList>
        <div className="mt-2 rounded-xl border bg-card p-4 shadow-sm sm:p-6">
          <TabsContent value="entrar">
            {/* key: com "Entrar com este e-mail", o formulário recomeça com o e-mail preenchido. */}
            <FormEntrar key={emailParaEntrar} emailInicial={emailParaEntrar} />
          </TabsContent>
          <TabsContent value="criar">
            <FormCriarConta
              aoEntrarComEmail={(email) => {
                setEmailParaEntrar(email)
                trocarAba('entrar')
              }}
            />
          </TabsContent>
        </div>
      </Tabs>
    </TelaDeAcesso>
  )
}
