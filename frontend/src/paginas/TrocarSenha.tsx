import { KeyRound } from 'lucide-react'
import { useId, useRef, useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { toast } from 'sonner'
import { CampoSenha } from '@/components/formulario/Campo'
import { BotaoEnviar, ErroDoEnvio } from '@/components/formulario/Envio'
import { Button } from '@/components/ui/button'
import { ErroApi, mensagemDeErro } from '@/lib/api'
import { focarPrimeiroErro, type Erros } from '@/lib/formulario'
import { DESTINO_POR_PAPEL, errosDeCampo, useTrocarSenha, useUsuarioAtual } from '@/lib/auth'
import { validarSenha } from '@/lib/validacao'

const CAMPOS = ['atual', 'nova', 'confirmacao'] as const
type CampoTroca = (typeof CAMPOS)[number]

/** Erros da API que pertencem a um campo (o resto vai para a linha perto do botão). */
function erroDoCampo(erro: unknown): Erros<CampoTroca> {
  if (!(erro instanceof ErroApi)) return {}
  if (erro.codigo === 'senha_atual_incorreta') return { atual: erro.message }
  if (erro.codigo === 'senha_nova_igual') return { nova: erro.message }
  const doServidor = errosDeCampo(erro)
  return {
    ...(doServidor.senha_atual ? { atual: doServidor.senha_atual } : {}),
    ...(doServidor.senha_nova ? { nova: doServidor.senha_nova } : {}),
  }
}

/**
 * /trocar-senha. Duas situações, o mesmo formulário:
 * - obrigatória (senha provisória do operador): "Crie sua nova senha", sem como pular;
 * - voluntária ("Trocar senha" no menu do usuário): pode cancelar e voltar.
 * Depois de trocar, vai para a tela do papel.
 */
export function TrocarSenha() {
  const id = useId()
  const navegar = useNavigate()
  const usuario = useUsuarioAtual()
  const trocar = useTrocarSenha()
  const [valores, setValores] = useState<Record<CampoTroca, string>>({
    atual: '',
    nova: '',
    confirmacao: '',
  })
  const [erros, setErros] = useState<Erros<CampoTroca>>({})
  const pressionouEnviar = useRef(false)

  // A rota protegida só renderiza esta tela com usuário carregado.
  const eu = usuario.data
  if (!eu) return null
  const obrigatoria = eu.deve_trocar_senha
  const destino = DESTINO_POR_PAPEL[eu.papel]

  function validar(campo: CampoTroca, v: Record<CampoTroca, string>): string | null {
    if (campo === 'atual') {
      return v.atual ? null : obrigatoria ? 'Informe a senha provisória' : 'Informe a senha atual'
    }
    if (campo === 'nova') {
      const fraca = validarSenha(v.nova)
      if (fraca) return fraca === 'Informe a senha' ? 'Informe a senha nova' : fraca
      if (v.atual && v.nova === v.atual) return 'A senha nova precisa ser diferente da atual'
      return null
    }
    if (!v.confirmacao) return 'Repita a senha nova'
    return v.confirmacao === v.nova ? null : 'As senhas não são iguais'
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
    const novos = Object.fromEntries(
      CAMPOS.map((campo) => [campo, validar(campo, valores)]),
    ) as Erros<CampoTroca>
    setErros(novos)
    if (CAMPOS.some((campo) => novos[campo])) {
      focarPrimeiroErro(id, CAMPOS, novos)
      return
    }
    trocar.mutate(
      { senha_atual: valores.atual, senha_nova: valores.nova },
      {
        onSuccess: () => {
          toast.success('Senha alterada')
          void navegar(destino, { replace: true })
        },
        onError: (erro) => {
          const doCampo = erroDoCampo(erro)
          if (Object.keys(doCampo).length > 0) {
            setErros((x) => ({ ...x, ...doCampo }))
            focarPrimeiroErro(id, CAMPOS, doCampo)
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
      <span
        aria-hidden="true"
        className="grid size-12 place-items-center rounded-xl bg-accent text-accent-foreground"
      >
        <KeyRound className="size-6" />
      </span>
      <h1 id="titulo-pagina" className="mt-4 text-2xl font-bold tracking-tight">
        {obrigatoria ? 'Crie sua nova senha' : 'Trocar senha'}
      </h1>
      <p className="mt-1 text-muted-foreground">
        {obrigatoria
          ? 'Você entrou com uma senha provisória. Crie a sua para continuar.'
          : 'As outras sessões abertas com a sua conta serão encerradas.'}
      </p>

      <form
        noValidate
        onSubmit={enviar}
        className="mt-6 space-y-5 rounded-xl border bg-card p-4 shadow-sm sm:p-6"
      >
        {/* Para o gerenciador de senhas saber de qual conta é a senha nova. */}
        <input type="email" name="email" autoComplete="username" value={eu.email} readOnly hidden />
        <CampoSenha
          id={`${id}-atual`}
          rotulo={obrigatoria ? 'Senha provisória' : 'Senha atual'}
          autoComplete="current-password"
          value={valores.atual}
          onChange={(e) => mudar('atual', e.target.value)}
          onBlur={() => aoSair('atual')}
          erro={erros.atual}
        />
        <CampoSenha
          id={`${id}-nova`}
          rotulo="Senha nova"
          autoComplete="new-password"
          dica="Mínimo de 8 caracteres, com letra e número."
          value={valores.nova}
          onChange={(e) => mudar('nova', e.target.value)}
          onBlur={() => aoSair('nova')}
          erro={erros.nova}
        />
        <CampoSenha
          id={`${id}-confirmacao`}
          rotulo="Confirme a senha nova"
          autoComplete="new-password"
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
          {!obrigatoria && (
            <Button asChild variant="ghost" size="lg" className="w-full">
              <Link to={destino}>Cancelar</Link>
            </Button>
          )}
        </div>
      </form>
    </section>
  )
}
