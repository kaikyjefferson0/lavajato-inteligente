import { LogOut } from 'lucide-react'
import { useId, useRef, useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { toast } from 'sonner'
import { CampoSenha } from '@/components/formulario/Campo'
import { BotaoEnviar, ErroDoEnvio } from '@/components/formulario/Envio'
import { RegrasDaSenha } from '@/components/formulario/RegrasDaSenha'
import { Button } from '@/components/ui/button'
import { ErroApi, mensagemDeErro } from '@/lib/api'
import {
  DESTINO_POR_PAPEL,
  errosDeCampo,
  useSair,
  useTrocarSenha,
  useUsuarioAtual,
} from '@/lib/auth'
import { focarPrimeiroErro, type Erros } from '@/lib/formulario'
import { useTituloDaPagina } from '@/lib/titulo'
import { validarSenha } from '@/lib/validacao'

const CAMPOS_VOLUNTARIA = ['atual', 'nova', 'confirmacao'] as const
// Na troca obrigatória a sessão acabou de ser aberta com a senha provisória: a API não a
// pede de novo, então a tela também não.
const CAMPOS_OBRIGATORIA = ['nova', 'confirmacao'] as const
type CampoTroca = (typeof CAMPOS_VOLUNTARIA)[number]

/** Por que a troca é pedida, conforme o papel: o operador recebeu a senha do admin ao ser
 * cadastrado; o cliente (ou outro operador) teve a senha redefinida pelo admin. */
const MOTIVO_DA_TROCA = {
  operador:
    'Por segurança, a senha que você recebeu do lava-jato é provisória. Crie a sua e siga para a operação.',
  cliente:
    'Sua senha foi redefinida pelo lava-jato e é provisória. Crie uma nova para continuar na sua conta.',
  admin: 'Sua senha é provisória. Crie uma nova para continuar.',
} as const

/**
 * /trocar-senha. Duas situações, o mesmo formulário:
 * - obrigatória (senha provisória do operador): "Crie sua nova senha", só senha nova e
 *   confirmação (sem repetir a provisória), sem como pular, com "Sair e entrar com outra
 *   conta" como saída;
 * - voluntária ("Trocar senha" no menu do usuário): pode cancelar e voltar.
 * Depois de trocar, aviso "Senha alterada" e a tela do papel.
 */
export function TrocarSenha() {
  const id = useId()
  const navegar = useNavigate()
  const usuario = useUsuarioAtual()
  const trocar = useTrocarSenha()
  const sair = useSair()
  const [valores, setValores] = useState<Record<CampoTroca, string>>({
    atual: '',
    nova: '',
    confirmacao: '',
  })
  const [erros, setErros] = useState<Erros<CampoTroca>>({})
  const pressionouEnviar = useRef(false)
  // Fixado na montagem: depois do sucesso o cache já diz deve_trocar_senha=false, e o título
  // e o botão não podem piscar para a versão voluntária antes de navegar.
  const [obrigatoria] = useState(() => usuario.data?.deve_trocar_senha ?? false)
  useTituloDaPagina(obrigatoria ? 'Crie sua nova senha' : 'Trocar senha')

  // A rota protegida só renderiza esta tela com usuário carregado.
  const eu = usuario.data
  if (!eu) return null
  const destino = DESTINO_POR_PAPEL[eu.papel]
  const campos: readonly CampoTroca[] = obrigatoria ? CAMPOS_OBRIGATORIA : CAMPOS_VOLUNTARIA
  // Na troca obrigatória a senha guardada é a provisória: o texto usa a palavra certa.
  const nomeDaAtual = obrigatoria ? 'provisória' : 'atual'

  function validar(campo: CampoTroca, v: Record<CampoTroca, string>): string | null {
    if (campo === 'atual') return v.atual ? null : `Informe a senha ${nomeDaAtual}`
    if (campo === 'nova') {
      if (!v.nova) return 'Crie a senha nova'
      const fraca = validarSenha(v.nova)
      if (fraca) return fraca
      if (v.atual && v.nova === v.atual) {
        return `A senha nova precisa ser diferente da ${nomeDaAtual}`
      }
      return null
    }
    if (!v.confirmacao) return 'Repita a senha nova'
    return v.confirmacao === v.nova ? null : 'As senhas não são iguais'
  }

  /** Erros da API que pertencem a um campo (o resto vai para a linha perto do botão). */
  function erroDoCampo(erro: unknown): Erros<CampoTroca> {
    if (!(erro instanceof ErroApi)) return {}
    if (erro.codigo === 'senha_atual_incorreta') return { atual: erro.message }
    if (erro.codigo === 'senha_nova_igual') {
      return { nova: `A senha nova precisa ser diferente da ${nomeDaAtual}` }
    }
    const doServidor = errosDeCampo(erro)
    return {
      ...(doServidor.senha_atual ? { atual: doServidor.senha_atual } : {}),
      ...(doServidor.senha_nova ? { nova: doServidor.senha_nova } : {}),
    }
  }

  function mudar(campo: CampoTroca, valor: string) {
    const novos = { ...valores, [campo]: valor }
    setValores(novos)
    // Depois de mostrar um erro, ele some assim que o valor fica certo.
    if (erros[campo]) setErros((x) => ({ ...x, [campo]: validar(campo, novos) }))
  }

  function aoSair(campo: CampoTroca) {
    if (pressionouEnviar.current || !valores[campo]) return
    setErros((x) => ({ ...x, [campo]: validar(campo, valores) }))
  }

  function enviar(evento: FormEvent) {
    evento.preventDefault()
    pressionouEnviar.current = false
    if (trocar.isPending) return
    const novos = Object.fromEntries(
      campos.map((campo) => [campo, validar(campo, valores)]),
    ) as Erros<CampoTroca>
    setErros(novos)
    if (campos.some((campo) => novos[campo])) {
      focarPrimeiroErro(id, campos, novos)
      return
    }
    trocar.mutate(
      obrigatoria
        ? { senha_nova: valores.nova }
        : { senha_atual: valores.atual, senha_nova: valores.nova },
      {
        onSuccess: () => {
          toast.success('Senha alterada', {
            description: 'Use a senha nova da próxima vez que entrar.',
          })
          void navegar(destino, { replace: true })
        },
        onError: (erro) => {
          const doCampo = erroDoCampo(erro)
          if (Object.keys(doCampo).length > 0) {
            setErros((x) => ({ ...x, ...doCampo }))
            focarPrimeiroErro(id, campos, doCampo)
          }
        },
      },
    )
  }

  const erroGeral =
    trocar.isError && Object.keys(erroDoCampo(trocar.error)).length === 0
      ? mensagemDeErro(trocar.error)
      : null

  return (
    <section aria-labelledby="titulo-pagina" className="mx-auto max-w-md">
      <h1 id="titulo-pagina" className="text-2xl font-bold tracking-tight">
        {obrigatoria ? 'Crie sua nova senha' : 'Trocar senha'}
      </h1>
      <p className="mt-1 text-muted-foreground">
        {obrigatoria
          ? MOTIVO_DA_TROCA[eu.papel]
          : 'Depois de salvar, as outras sessões abertas com a sua conta são encerradas.'}
      </p>
      <p className="mt-3 text-sm text-muted-foreground">
        Conta: <span className="font-semibold break-all text-foreground">{eu.email}</span>
      </p>

      <form
        noValidate
        onSubmit={enviar}
        className="mt-6 space-y-5 rounded-xl border bg-card p-4 shadow-sm sm:p-6"
      >
        {/* Para o gerenciador de senhas saber de qual conta é a senha nova. */}
        <input type="email" name="email" autoComplete="username" value={eu.email} readOnly hidden />
        {!obrigatoria && (
          <CampoSenha
            id={`${id}-atual`}
            rotulo="Senha atual"
            autoComplete="current-password"
            enterKeyHint="next"
            value={valores.atual}
            onChange={(e) => mudar('atual', e.target.value)}
            onBlur={() => aoSair('atual')}
            erro={erros.atual}
          />
        )}
        <CampoSenha
          id={`${id}-nova`}
          rotulo="Senha nova"
          autoComplete="new-password"
          enterKeyHint="next"
          dica={<RegrasDaSenha senha={valores.nova} />}
          value={valores.nova}
          onChange={(e) => mudar('nova', e.target.value)}
          onBlur={() => aoSair('nova')}
          erro={erros.nova}
        />
        <CampoSenha
          id={`${id}-confirmacao`}
          rotulo="Confirme a senha nova"
          rotuloMostrar="Mostrar confirmação da senha"
          autoComplete="new-password"
          enterKeyHint="done"
          value={valores.confirmacao}
          onChange={(e) => mudar('confirmacao', e.target.value)}
          onBlur={() => aoSair('confirmacao')}
          erro={erros.confirmacao}
        />
        <div className="space-y-3 pt-1">
          <ErroDoEnvio mensagem={erroGeral} />
          <BotaoEnviar
            enviando={trocar.isPending}
            texto={obrigatoria ? 'Criar senha e continuar' : 'Salvar senha nova'}
            textoEnviando="Salvando…"
            aoPressionar={() => (pressionouEnviar.current = true)}
          />
          {obrigatoria ? (
            <Button
              type="button"
              variant="ghost"
              size="lg"
              className="w-full"
              disabled={sair.isPending}
              onClick={() =>
                sair.mutate(undefined, {
                  onSettled: () => {
                    toast('Você saiu da conta')
                    void navegar('/login', { replace: true })
                  },
                })
              }
            >
              <LogOut aria-hidden="true" className="size-5" />
              Sair e entrar com outra conta
            </Button>
          ) : (
            <Button asChild variant="ghost" size="lg" className="w-full">
              <Link to={destino}>Cancelar</Link>
            </Button>
          )}
        </div>
      </form>
    </section>
  )
}
