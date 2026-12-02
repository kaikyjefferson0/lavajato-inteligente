import {
  CalendarClock,
  CarFront,
  Check,
  CircleCheck,
  Droplets,
  Hourglass,
  LinkIcon,
  PackageCheck,
  UserPlus,
  WifiOff,
  XCircle,
} from 'lucide-react'
import type { ReactNode } from 'react'
import { Link, useParams } from 'react-router'
import { AoVivo } from '@/components/estado/AoVivo'
import { Carregando, ErroAoCarregar, Esqueleto } from '@/components/estado/Estados'
import { Button } from '@/components/ui/button'
import { useAcompanhamento, type Acompanhamento } from '@/lib/acompanhamento'
import { cercaDe, horaEmRecife, mensagemAmigavel, ordinal, type StatusAtendimento } from '@/lib/agenda'
import { ErroApi } from '@/lib/api'
import { useTituloDaPagina } from '@/lib/titulo'
import { cn } from '@/lib/utils'

/**
 * Linha do tempo do pedido: Chegou → Na fila → Lavando → Pronto → Entregue. A etapa atual tem
 * `aria-current="step"`, o nome em negrito e o círculo cheio; as anteriores ganham o check e a
 * palavra "(feito)" para o leitor de tela. Status nunca só pela cor.
 */
const ETAPAS = [
  { chave: 'chegou', nome: 'Chegou', hora: (a: Acompanhamento) => a.chegada_em },
  { chave: 'fila', nome: 'Na fila', hora: () => null },
  { chave: 'lavando', nome: 'Lavando', hora: (a: Acompanhamento) => a.iniciado_em },
  { chave: 'pronto', nome: 'Pronto', hora: (a: Acompanhamento) => a.concluido_em },
  { chave: 'entregue', nome: 'Entregue', hora: () => null },
] as const

/** Índice da etapa atual. -1: ainda não chegou (agendado) ou encerrado sem lavar. */
const ETAPA_DO_STATUS: Partial<Record<StatusAtendimento, number>> = {
  aguardando: 1,
  em_lavagem: 2,
  concluido: 3,
  entregue: 4,
}

function LinhaDoTempo({ dados }: { dados: Acompanhamento }) {
  const atual = ETAPA_DO_STATUS[dados.status] ?? -1
  const terminou = dados.status === 'entregue'
  return (
    <ol aria-label="Etapas do seu pedido" className="space-y-0">
      {ETAPAS.map((etapa, i) => {
        const feita = i < atual || (terminou && i === atual)
        const agora = i === atual && !terminou
        const hora = etapa.hora(dados)
        const ultima = i === ETAPAS.length - 1
        return (
          <li
            key={etapa.chave}
            aria-current={agora ? 'step' : undefined}
            className="relative flex gap-3 pb-5 last:pb-0"
          >
            {!ultima && (
              <span
                aria-hidden="true"
                className={cn(
                  'absolute top-8 bottom-0 left-[0.9375rem] w-0.5 -translate-x-1/2',
                  i < atual ? 'bg-primary' : 'bg-border',
                )}
              />
            )}
            <span
              aria-hidden="true"
              className={cn(
                'relative flex size-8 shrink-0 items-center justify-center rounded-full border-2 text-sm font-bold',
                agora && 'border-primary bg-primary text-primary-foreground',
                feita && 'border-primary bg-card text-primary',
                !feita && !agora && 'border-border bg-card text-muted-foreground',
              )}
            >
              {feita ? <Check className="size-4" /> : i + 1}
            </span>
            <span className="flex min-h-8 flex-1 flex-wrap items-center justify-between gap-x-3">
              <span className={cn(agora ? 'font-bold text-foreground' : feita ? 'text-foreground' : 'text-muted-foreground')}>
                {etapa.nome}
                {feita && <span className="sr-only"> (feito)</span>}
                {agora && <span className="sr-only"> (agora)</span>}
              </span>
              {hora && (feita || agora) && (
                <span className="numeros text-sm text-muted-foreground">
                  <span className="sr-only">às </span>
                  {horaEmRecife(hora)}
                </span>
              )}
            </span>
          </li>
        )
      })}
    </ol>
  )
}

/** "Pronto por volta de 14:35" (a estimativa não promete exatidão; atrasado nunca mostra hora passada). */
function Previsao({ dados }: { dados: Acompanhamento }) {
  if (dados.atrasado) return <>Está levando um pouco mais que o previsto.</>
  if (!dados.previsto) return null
  return (
    <>
      Pronto por volta de <span className="numeros">{horaEmRecife(dados.previsto)}</span>
      {dados.status === 'aguardando' && dados.minutos_restantes !== null && (
        // Muda a cada minuto: fica fora da leitura automática (o horário já diz o mesmo).
        <span aria-hidden="true" className="block text-base font-normal text-muted-foreground">
          ({cercaDe(dados.minutos_restantes)})
        </span>
      )}
    </>
  )
}

type Destaque = { icone: ReactNode; titulo: string; texto?: ReactNode; tom: 'normal' | 'sucesso' | 'neutro' }

function destaque(dados: Acompanhamento): Destaque {
  const icone = 'size-8 shrink-0'
  switch (dados.status) {
    case 'agendado':
      return {
        icone: <CalendarClock aria-hidden="true" className={cn(icone, 'text-primary')} />,
        titulo: 'Esperando você chegar',
        texto: 'Quando o lava-jato registrar a sua chegada, o seu lugar na fila aparece aqui.',
        tom: 'normal',
      }
    case 'aguardando':
      return {
        icone: <Hourglass aria-hidden="true" className={cn(icone, 'text-primary')} />,
        titulo: dados.posicao === 1 ? 'Você é o próximo' : dados.posicao ? `${ordinal(dados.posicao)} na fila` : 'Na fila',
        texto: dados.posicao === 1 ? 'Seu carro é o próximo a entrar na lavagem.' : 'A posição atualiza sozinha.',
        tom: 'normal',
      }
    case 'em_lavagem':
      return {
        icone: <Droplets aria-hidden="true" className={cn(icone, 'text-primary')} />,
        titulo: 'Seu carro está sendo lavado',
        tom: 'normal',
      }
    case 'concluido':
      return {
        icone: <CircleCheck aria-hidden="true" className={cn(icone, 'text-success')} />,
        titulo: 'Pronto para retirada',
        texto: 'Pode vir buscar: é só passar no balcão.',
        tom: 'sucesso',
      }
    case 'entregue':
      return {
        icone: <PackageCheck aria-hidden="true" className={cn(icone, 'text-success')} />,
        titulo: 'Carro entregue',
        texto: 'Obrigado pela preferência. Volte sempre!',
        tom: 'sucesso',
      }
    default:
      return {
        icone: <XCircle aria-hidden="true" className={cn(icone, 'text-muted-foreground')} />,
        titulo: dados.status === 'nao_compareceu' ? 'Atendimento encerrado' : 'Atendimento cancelado',
        texto: 'Se precisar, fale com o lava-jato.',
        tom: 'neutro',
      }
  }
}

function Pedido({ dados }: { dados: Acompanhamento }) {
  const { icone, titulo, texto, tom } = destaque(dados)
  const comPrevisao = dados.status === 'aguardando' || dados.status === 'em_lavagem'
  return (
    <>
      {/* A frase de status é anunciada quando muda (a página atualiza sozinha). */}
      <section
        aria-live="polite"
        aria-atomic="true"
        aria-label="Situação agora"
        className={cn(
          'flex items-start gap-3 rounded-xl border p-4',
          tom === 'sucesso' ? 'border-success/30 bg-success-soft' : tom === 'neutro' ? 'bg-muted' : 'bg-card shadow-sm',
        )}
      >
        {icone}
        <div className="min-w-0">
          <p className="text-2xl font-bold tracking-tight text-balance">{titulo}</p>
          {comPrevisao && (dados.previsto || dados.atrasado) && (
            <p className="mt-1 text-lg font-semibold">
              <Previsao dados={dados} />
            </p>
          )}
          {texto && <p className="mt-1 text-muted-foreground">{texto}</p>}
        </div>
      </section>

      <section aria-labelledby="etapas-titulo" className="rounded-xl border bg-card p-4 shadow-xs">
        <h2 id="etapas-titulo" className="mb-4 font-semibold">
          Andamento
        </h2>
        <LinhaDoTempo dados={dados} />
      </section>
    </>
  )
}

function LinkExpirado({ limite }: { limite: boolean }) {
  return (
    <section role="alert" className="rounded-xl border bg-card p-6 text-center shadow-xs">
      <LinkIcon aria-hidden="true" className="mx-auto size-8 text-muted-foreground" />
      <h1 className="mt-3 text-xl font-bold tracking-tight">
        {limite ? 'Muitas tentativas' : 'Este link expirou ou não existe'}
      </h1>
      <p className="mt-2 text-muted-foreground">
        {limite
          ? 'Espere alguns minutos e abra o link de novo.'
          : 'O acompanhamento fica disponível até 24 horas depois da entrega do carro. Confira se o link está completo.'}
      </p>
      <Button asChild variant="outline" className="mt-5">
        <Link to="/">Ir para a página inicial</Link>
      </Button>
    </section>
  )
}

/** Rodapé: o caminho para a próxima lavagem (o link é de quem ainda não tem conta, como o balcão). */
function Convite() {
  return (
    <aside aria-labelledby="convite-titulo" className="flex flex-col gap-3 border-t pt-5 sm:flex-row sm:items-center">
      <p id="convite-titulo" className="flex-1 font-semibold text-balance">
        Gostou? Crie sua conta e agende a próxima lavagem
      </p>
      <Button asChild size="lg">
        <Link to="/login?aba=criar">
          <UserPlus aria-hidden="true" className="size-5" />
          Criar conta
        </Link>
      </Button>
    </aside>
  )
}

/** /acompanhar/:token: pública, aberta pelo botão do WhatsApp ou pelo link do wa.me. */
export function Acompanhar() {
  const { token = '' } = useParams()
  const { consulta, conexao } = useAcompanhamento(token)
  const dados = consulta.data
  useTituloDaPagina(dados ? 'Acompanhe sua lavagem' : 'Acompanhamento')

  const erro = consulta.error
  const expirado = erro instanceof ErroApi && (erro.status === 404 || erro.status === 429)

  return (
    <div className="mx-auto max-w-md space-y-5">
      {/* O token está na URL: a página não entra em buscadores nem vaza no Referer (o React 19
          leva estas tags para o <head>). */}
      <meta name="robots" content="noindex, nofollow" />
      <meta name="referrer" content="no-referrer" />
      {expirado ? (
        <LinkExpirado limite={erro.status === 429} />
      ) : consulta.isPending ? (
        <Carregando rotulo="Carregando o seu pedido…">
          <Esqueleto className="h-16" />
          <Esqueleto className="h-24" />
          <Esqueleto className="h-64" />
        </Carregando>
      ) : !dados ? (
        <ErroAoCarregar
          mensagem={`Não deu para carregar o seu pedido. ${mensagemAmigavel(erro)}`}
          aoTentarDeNovo={() => void consulta.refetch()}
          tentando={consulta.isFetching}
        />
      ) : (
        <>
          <header className="space-y-1">
            <div className="flex flex-wrap items-baseline justify-between gap-x-3">
              <h1 tabIndex={-1} className="text-2xl font-bold tracking-tight focus:outline-none">
                Olá, {dados.primeiro_nome}!
              </h1>
              <AoVivo estado={conexao} />
            </div>
            <p className="flex flex-wrap items-center gap-x-2 text-muted-foreground">
              <CarFront aria-hidden="true" className="size-4 shrink-0" />
              <span className="text-foreground">{dados.veiculo}</span>
              <span aria-hidden="true">·</span>
              <span>{dados.tipo_lavagem}</span>
            </p>
          </header>
          <Pedido dados={dados} />
          {/* Mesmo com dados na tela, uma busca que falhou avisa (os dados podem estar velhos). */}
          {consulta.isError && (
            <p role="status" className="flex items-center gap-2 text-sm text-warning">
              <WifiOff aria-hidden="true" className="size-4" />
              Sem conexão agora. Mostrando a última atualização.
            </p>
          )}
          <Convite />
        </>
      )}
    </div>
  )
}
