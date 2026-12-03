/**
 * Aba Ao vivo do /admin (seção 14): o que está acontecendo agora no lava-jato, sem nenhuma ação
 * (para operar, "Abrir operação"). Indicadores do dia, vagas, fila na ordem, prontos e quem ainda
 * vai chegar.
 *
 * Não tem rota própria: a fila vem do mesmo SSE do /operador (`useTempoReal`, só enquanto a aba
 * está aberta), a agenda de GET /atendimentos?data=hoje e os números de dinheiro de GET /relatorios
 * de hoje. Cada evento `fila` atualiza a fila no cache e pede de novo a agenda e o relatório.
 */
import { CalendarClock, CarFront, CircleCheck, Hourglass, ListOrdered, Timer } from 'lucide-react'
import { useId, type ReactNode } from 'react'
import { DadosDoCarro, Selos, Termino } from '@/components/atendimento/Partes'
import { AoVivo } from '@/components/estado/AoVivo'
import { Carregando, ErroAoCarregar, Esqueleto } from '@/components/estado/Estados'
import { ItensComPonto } from '@/components/texto/ItensComPonto'
import { Badge } from '@/components/ui/badge'
import {
  haQuantoTempo,
  hojeEmRecife,
  horaEmRecife,
  mensagemAmigavel,
  minutosDesde,
  MOTIVO_DA_FILA,
  ordinal,
  prontoDesde,
  useAgoraPorMinuto,
  useAtendimentosDoDia,
  useFilaDaEquipe,
  type Atendimento,
  type CarroLavando,
  type FilaDaEquipe,
  type ProntoParaEntrega,
} from '@/lib/agenda'
import { formatarMinutos, formatarReais, useRelatorio, type Relatorio } from '@/lib/relatorios'
import { useTempoReal } from '@/lib/tempo-real'
import { cn } from '@/lib/utils'

const CARTAO = 'rounded-xl border bg-card p-4 shadow-sm'

// --- Indicadores do dia -----------------------------------------------------------------------

type Indicador = { rotulo: string; valor: string; dica: string }

function plural(n: number, um: string, varios: string): string {
  return `${n} ${n === 1 ? um : varios}`
}

function indicadores(
  fila: FilaDaEquipe,
  paraChegar: Atendimento[] | undefined,
  relatorio: Relatorio | undefined,
): Indicador[] {
  const lavando = fila.em_lavagem.length
  const livres = Math.max(0, fila.vagas - lavando)
  const proximo = fila.ordem[0]?.atendimento
  const proximaChegada = paraChegar?.[0]
  return [
    {
      rotulo: 'Na fila',
      valor: String(fila.ordem.length),
      dica: proximo ? `Próximo: ${proximo.nome_cliente}` : 'Ninguém esperando',
    },
    {
      rotulo: 'Lavando',
      valor: `${lavando} de ${fila.vagas}`,
      dica: livres === 0 ? 'Todas as vagas ocupadas' : plural(livres, 'vaga livre', 'vagas livres'),
    },
    {
      rotulo: 'Prontos',
      valor: String(fila.concluidos.length),
      dica: 'Aguardando retirada',
    },
    {
      rotulo: 'Para chegar',
      valor: paraChegar ? String(paraChegar.length) : '—',
      dica: proximaChegada?.horario_agendado
        ? `Próximo às ${proximaChegada.horario_agendado}`
        : paraChegar
          ? 'Nenhum agendamento pendente'
          : 'Agenda indisponível',
    },
    {
      rotulo: 'Entregues hoje',
      valor: relatorio ? String(relatorio.totais.atendimentos) : '—',
      dica: relatorio?.tempos_min.espera.mediana != null
        ? `Espera típica: ${formatarMinutos(relatorio.tempos_min.espera.mediana)}`
        : 'Espera típica: sem dados',
    },
    {
      rotulo: 'Faturamento hoje',
      valor: relatorio ? formatarReais(relatorio.totais.faturamento_centavos) : '—',
      dica: 'Dos carros entregues',
    },
  ]
}

function Indicadores({ itens }: { itens: Indicador[] }) {
  return (
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
      {itens.map((item) => (
        <div key={item.rotulo} className={cn(CARTAO, 'flex min-w-0 flex-col gap-0.5 p-3 sm:p-4')}>
          <dt className="text-sm font-medium text-muted-foreground">{item.rotulo}</dt>
          <dd className="numeros text-[1.375rem] leading-tight font-bold tracking-tight">{item.valor}</dd>
          <dd className="line-clamp-2 text-sm text-pretty text-muted-foreground" title={item.dica}>
            {item.dica}
          </dd>
        </div>
      ))}
    </dl>
  )
}

// --- Blocos ------------------------------------------------------------------------------------

function Bloco({
  titulo,
  icone,
  contagem,
  children,
}: {
  titulo: string
  icone: ReactNode
  contagem?: string
  children: ReactNode
}) {
  const id = useId()
  return (
    <section aria-labelledby={id} className={cn(CARTAO, 'space-y-3')}>
      <h3 id={id} className="flex items-center gap-2 text-lg font-bold tracking-tight">
        {icone}
        {titulo}
        {contagem && <span className="numeros text-base font-medium text-muted-foreground">({contagem})</span>}
      </h3>
      {children}
    </section>
  )
}

function Nada({ children }: { children: ReactNode }) {
  return <p className="rounded-lg border border-dashed px-3 py-4 text-center text-muted-foreground">{children}</p>
}

/** Quanto da lavagem já passou, pelo tempo do tipo: a barra é só visual, o texto diz o mesmo. */
function Andamento({ carro, agora }: { carro: CarroLavando; agora: Date }) {
  if (!carro.iniciado_em || !carro.duracao_min) return null
  const feito = Math.min(1, minutosDesde(carro.iniciado_em, agora) / carro.duracao_min)
  return (
    <div aria-hidden="true" className="h-1.5 overflow-hidden rounded-full bg-muted">
      <div
        className={cn('h-full rounded-full', carro.atrasado ? 'bg-warning' : 'bg-primary')}
        style={{ width: `${Math.round(feito * 100)}%` }}
      />
    </div>
  )
}

function Vagas({ fila, agora }: { fila: FilaDaEquipe; agora: Date }) {
  const livres = Math.max(0, fila.vagas - fila.em_lavagem.length)
  return (
    <Bloco
      titulo="Vagas"
      icone={<CarFront aria-hidden="true" className="size-5 text-muted-foreground" />}
      contagem={`${fila.em_lavagem.length} de ${fila.vagas} ocupadas`}
    >
      <ul className="grid gap-2 sm:grid-cols-2">
        {fila.em_lavagem.map((carro) => (
          <li key={carro.id} className="space-y-1.5 rounded-lg border bg-background p-3">
            <p className="font-semibold">{carro.nome_cliente}</p>
            <DadosDoCarro atendimento={carro} />
            <p className={cn('text-sm', carro.atrasado ? 'font-medium text-warning' : 'text-muted-foreground')}>
              {carro.iniciado_em ? `Lavando ${haQuantoTempo(minutosDesde(carro.iniciado_em, agora))}` : 'Lavando'}
            </p>
            <Andamento carro={carro} agora={agora} />
            <Termino previsto={carro.previsto} atrasado={carro.atrasado} className="text-sm" />
          </li>
        ))}
        {Array.from({ length: livres }, (_, i) => (
          <li
            key={`livre-${i}`}
            className="flex min-h-24 items-center justify-center rounded-lg border border-dashed text-muted-foreground"
          >
            Vaga livre
          </li>
        ))}
      </ul>
    </Bloco>
  )
}

function FilaAgora({ fila }: { fila: FilaDaEquipe }) {
  return (
    <Bloco
      titulo="Fila agora"
      icone={<ListOrdered aria-hidden="true" className="size-5 text-muted-foreground" />}
      contagem={String(fila.ordem.length)}
    >
      {fila.ordem.length === 0 ? (
        <Nada>Ninguém esperando na fila.</Nada>
      ) : (
        <ol className="divide-y">
          {fila.ordem.map((item) => (
            <li key={item.atendimento.id} className="flex gap-3 py-2.5 first:pt-0 last:pb-0">
              <span className="numeros w-8 shrink-0 text-lg font-bold" aria-label={`${ordinal(item.posicao)} da fila`}>
                {ordinal(item.posicao)}
              </span>
              <div className="min-w-0 flex-1 space-y-1">
                <p className="flex flex-wrap items-center gap-x-2 gap-y-1 font-semibold">
                  {item.atendimento.nome_cliente}
                  <Selos atendimento={item.atendimento} />
                </p>
                <DadosDoCarro atendimento={item.atendimento} />
                <p className="text-sm text-muted-foreground">
                  <ItensComPonto
                    itens={[
                      MOTIVO_DA_FILA[item.motivo],
                      item.atendimento.chegada_em && (
                        <span key="chegou">
                          chegou às <span className="numeros">{horaEmRecife(item.atendimento.chegada_em)}</span>
                        </span>
                      ),
                    ]}
                  />
                </p>
                <Termino previsto={item.previsto} atrasado={false} className="text-sm" />
              </div>
            </li>
          ))}
        </ol>
      )}
    </Bloco>
  )
}

function Prontos({ itens, agora }: { itens: ProntoParaEntrega[]; agora: Date }) {
  // Do mais antigo para o mais novo, como na aba Prontos do operador: quem espera mais vem antes.
  const ordenados = [...itens].reverse()
  return (
    <Bloco
      titulo="Prontos para retirada"
      icone={<CircleCheck aria-hidden="true" className="size-5 text-muted-foreground" />}
      contagem={String(itens.length)}
    >
      {ordenados.length === 0 ? (
        <Nada>Nenhum carro esperando retirada.</Nada>
      ) : (
        <ul className="divide-y">
          {ordenados.map((pronto) => {
            const antigo = pronto.concluido_em ? prontoDesde(pronto.concluido_em, agora) : null
            return (
              <li key={pronto.id} className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1 py-2.5 first:pt-0 last:pb-0">
                <div className="min-w-0 flex-1 space-y-1">
                  <p className="flex flex-wrap items-center gap-x-2 gap-y-1 font-semibold">
                    {pronto.nome_cliente}
                    {antigo && <Badge variant="alerta">{antigo}</Badge>}
                  </p>
                  <DadosDoCarro atendimento={pronto} />
                  {pronto.concluido_em && (
                    <p className="text-sm text-muted-foreground">
                      Pronto {haQuantoTempo(minutosDesde(pronto.concluido_em, agora))}
                    </p>
                  )}
                </div>
                <p className="numeros font-semibold whitespace-nowrap">
                  <span className="sr-only">A cobrar: </span>
                  {formatarReais(pronto.valor_a_cobrar_centavos)}
                </p>
              </li>
            )
          })}
        </ul>
      )}
    </Bloco>
  )
}

function AindaVaoChegar({
  agenda,
}: {
  agenda: ReturnType<typeof useAtendimentosDoDia>
}) {
  const itens = agenda.data?.filter((a) => a.status === 'agendado') ?? []
  const faltas = agenda.data?.filter((a) => a.status === 'nao_compareceu').length ?? 0
  return (
    <Bloco
      titulo="Ainda vão chegar hoje"
      icone={<CalendarClock aria-hidden="true" className="size-5 text-muted-foreground" />}
      contagem={agenda.data ? String(itens.length) : undefined}
    >
      {agenda.isPending ? (
        <Carregando rotulo="Carregando a agenda…">
          <Esqueleto className="h-16" />
        </Carregando>
      ) : agenda.isError ? (
        <ErroAoCarregar
          mensagem={`Não deu para carregar a agenda. ${mensagemAmigavel(agenda.error)}`}
          aoTentarDeNovo={() => void agenda.refetch()}
          tentando={agenda.isFetching}
        />
      ) : itens.length === 0 ? (
        <Nada>Nenhum agendamento pendente para hoje.</Nada>
      ) : (
        <ul className="divide-y">
          {itens.map((a) => (
            <li key={a.id} className="flex gap-3 py-2.5 first:pt-0 last:pb-0">
              <span className="numeros w-12 shrink-0 font-bold">{a.horario_agendado}</span>
              <div className="min-w-0 flex-1 space-y-1">
                <p className="font-semibold">{a.nome_cliente}</p>
                <DadosDoCarro atendimento={a} />
              </div>
            </li>
          ))}
        </ul>
      )}
      {faltas > 0 && (
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          <Hourglass aria-hidden="true" className="size-4 shrink-0" />
          {faltas === 1 ? '1 cliente não compareceu hoje.' : `${faltas} clientes não compareceram hoje.`}
        </p>
      )}
    </Bloco>
  )
}

// --- A aba -------------------------------------------------------------------------------------

/** Uma frase para o leitor de tela quando a fila muda: um anúncio só, nunca um por número. */
function resumoParaLeitor(fila: FilaDaEquipe): string {
  return [
    plural(fila.ordem.length, 'carro na fila', 'carros na fila'),
    `${fila.em_lavagem.length} de ${fila.vagas} vagas ocupadas`,
    plural(fila.concluidos.length, 'pronto', 'prontos'),
  ].join(', ')
}

export function AbaAoVivo() {
  useTempoReal()
  const hoje = hojeEmRecife()
  const agora = useAgoraPorMinuto()
  const fila = useFilaDaEquipe()
  const agenda = useAtendimentosDoDia(hoje)
  const relatorio = useRelatorio({ de: hoje, ate: hoje })
  const paraChegar = agenda.data?.filter((a) => a.status === 'agendado')

  let conteudo: ReactNode
  if (fila.isPending) {
    conteudo = (
      <Carregando rotulo="Carregando o que está acontecendo agora…">
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
          {Array.from({ length: 6 }, (_, i) => (
            <Esqueleto key={i} className="h-24" />
          ))}
        </div>
        <div className="grid gap-4 lg:grid-cols-2">
          <Esqueleto className="h-56" />
          <Esqueleto className="h-56" />
        </div>
      </Carregando>
    )
  } else if (fila.isError) {
    conteudo = (
      <ErroAoCarregar
        mensagem={`Não deu para carregar a fila. ${mensagemAmigavel(fila.error)}`}
        aoTentarDeNovo={() => void fila.refetch()}
        tentando={fila.isFetching}
      />
    )
  } else {
    conteudo = (
      <div className="space-y-4">
        <Indicadores itens={indicadores(fila.data, paraChegar, relatorio.data)} />
        {relatorio.isError && (
          <ErroAoCarregar
            mensagem={`Não deu para carregar as entregas de hoje. ${mensagemAmigavel(relatorio.error)}`}
            aoTentarDeNovo={() => void relatorio.refetch()}
            tentando={relatorio.isFetching}
          />
        )}
        <p role="status" aria-atomic="true" className="sr-only">
          {resumoParaLeitor(fila.data)}
        </p>
        <div className="grid items-start gap-4 lg:grid-cols-2">
          <div className="space-y-4">
            <Vagas fila={fila.data} agora={agora} />
            <Prontos itens={fila.data.concluidos} agora={agora} />
          </div>
          <div className="space-y-4">
            <FilaAgora fila={fila.data} />
            <AindaVaoChegar agenda={agenda} />
          </div>
        </div>
      </div>
    )
  }

  return (
    <section aria-labelledby="titulo-ao-vivo" className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <div className="space-y-1">
          <h2 id="titulo-ao-vivo" className="text-xl font-bold tracking-tight">
            Ao vivo
          </h2>
          <p className="flex items-center gap-2 text-muted-foreground">
            <Timer aria-hidden="true" className="size-4 shrink-0" />
            Atualiza sozinho a cada mudança na operação.
          </p>
        </div>
        <AoVivo />
      </div>
      {conteudo}
    </section>
  )
}
