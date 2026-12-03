import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useId, useRef, useState, type FormEvent } from 'react'
import { toast } from 'sonner'
import { CaixaDeMarcar } from '@/components/formulario/CaixaDeMarcar'
import { Campo } from '@/components/formulario/Campo'
import { BotaoEnviar, ErroDoEnvio } from '@/components/formulario/Envio'
import { Carregando, Esqueleto } from '@/components/estado/Estados'
import { api, mensagemDeErro } from '@/lib/api'
import { CHAVE_USUARIO, errosDeCampo, useUsuarioAtual, type Usuario } from '@/lib/auth'
import { focarPrimeiroErro, type Erros } from '@/lib/formulario'
import { useTituloDaPagina } from '@/lib/titulo'
import { digitosDoCelular, mascararCelular, validarCelular, validarNome } from '@/lib/validacao'

type DadosPerfil = { nome: string; celular: string; whatsapp_consentimento: boolean }
type CampoPerfil = 'nome' | 'celular'
const CAMPOS: readonly CampoPerfil[] = ['nome', 'celular']
const VALIDADORES: Record<CampoPerfil, (v: string) => string | null> = {
  nome: validarNome,
  celular: validarCelular,
}

function useSalvarPerfil() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (dados: DadosPerfil) => api.patch<Usuario>('/usuarios/eu', dados),
    // A resposta já é o usuário salvo: o cabeçalho e o agendamento leem dele.
    onSuccess: (usuario) => queryClient.setQueryData(CHAVE_USUARIO, usuario),
  })
}

function FormPerfil({ eu }: { eu: Usuario }) {
  const id = useId()
  const salvar = useSalvarPerfil()
  const [valores, setValores] = useState<Record<CampoPerfil, string>>({
    nome: eu.nome,
    celular: mascararCelular(eu.celular ?? ''),
  })
  const [consentimento, setConsentimento] = useState(eu.whatsapp_consentimento)
  const [erros, setErros] = useState<Erros<CampoPerfil>>({})
  const pressionouEnviar = useRef(false)

  function mudar(campo: CampoPerfil, valor: string) {
    setValores((v) => ({ ...v, [campo]: valor }))
    if (erros[campo]) setErros((x) => ({ ...x, [campo]: VALIDADORES[campo](valor) }))
  }

  function aoSair(campo: CampoPerfil) {
    if (pressionouEnviar.current) return
    if (valores[campo]) setErros((x) => ({ ...x, [campo]: VALIDADORES[campo](valores[campo]) }))
  }

  function enviar(evento: FormEvent) {
    evento.preventDefault()
    pressionouEnviar.current = false
    if (salvar.isPending) return
    const novos = Object.fromEntries(CAMPOS.map((c) => [c, VALIDADORES[c](valores[c])])) as Erros<CampoPerfil>
    setErros(novos)
    if (CAMPOS.some((c) => novos[c])) {
      focarPrimeiroErro(id, CAMPOS, novos)
      return
    }
    salvar.mutate(
      {
        nome: valores.nome.trim(),
        celular: digitosDoCelular(valores.celular),
        whatsapp_consentimento: consentimento,
      },
      {
        onSuccess: () => toast('Perfil salvo'),
        onError: (erro) => {
          const doServidor = errosDeCampo(erro) as Erros<CampoPerfil>
          if (Object.keys(doServidor).length) {
            setErros((x) => ({ ...x, ...doServidor }))
            focarPrimeiroErro(id, CAMPOS, doServidor)
          }
        },
      },
    )
  }

  const erroGeral =
    salvar.isError && Object.keys(errosDeCampo(salvar.error)).length === 0 ? mensagemDeErro(salvar.error) : null

  return (
    <form noValidate onSubmit={enviar} className="space-y-5 rounded-xl border bg-card p-4 shadow-sm sm:p-6">
      <p className="text-sm text-muted-foreground">
        E-mail da conta: <span className="font-semibold break-all text-foreground">{eu.email}</span>
      </p>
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
      <Campo
        id={`${id}-celular`}
        rotulo="Celular"
        type="tel"
        inputMode="tel"
        autoComplete="tel-national"
        enterKeyHint="done"
        dica="Com DDD. Exemplo: (81) 99999-9999"
        value={valores.celular}
        onChange={(e) => mudar('celular', mascararCelular(e.target.value))}
        onBlur={() => aoSair('celular')}
        erro={erros.celular}
      />
      <CaixaDeMarcar
        id={`${id}-whatsapp`}
        rotulo="Quero receber avisos da minha lavagem pelo WhatsApp"
        marcado={consentimento}
        aoMudar={setConsentimento}
        dica="Só mandamos avisos da sua lavagem, para o celular acima. Desmarque quando quiser parar."
      />
      <div className="space-y-3 pt-1">
        <ErroDoEnvio mensagem={erroGeral} />
        <BotaoEnviar
          enviando={salvar.isPending}
          texto="Salvar"
          textoEnviando="Salvando…"
          aoPressionar={() => (pressionouEnviar.current = true)}
        />
      </div>
    </form>
  )
}

/** /perfil (só cliente): nome, celular e o consentimento do WhatsApp (PATCH /usuarios/eu). */
export function Perfil() {
  useTituloDaPagina('Meu perfil')
  const eu = useUsuarioAtual()

  return (
    <section aria-labelledby="titulo-pagina" className="mx-auto max-w-md">
      <h1 id="titulo-pagina" className="text-2xl font-bold tracking-tight">
        Meu perfil
      </h1>
      <p className="mt-1 mb-6 text-muted-foreground">Seus dados para o lava-jato falar com você.</p>
      {eu.data ? (
        <FormPerfil eu={eu.data} />
      ) : (
        <Carregando rotulo="Carregando o seu perfil…">
          <Esqueleto className="h-72" />
        </Carregando>
      )}
    </section>
  )
}
