/**
 * Aba Finanças do /admin (seção 14): faturamento, atendimentos, ticket médio, o gráfico por dia,
 * os agrupamentos (tipo, forma de pagamento, operador) e os tempos, de GET /relatorios.
 *
 * Conta só os carros entregues, pelo dia da entrega em Recife. O gráfico é um SVG simples
 * (sem biblioteca), com resumo em texto e a tabela dos mesmos valores como alternativa.
 */
import { CalendarRange, Info, ReceiptText } from 'lucide-react'
import { useId, useState, type ReactNode } from 'react'
import { GrupoDeOpcoes } from '@/components/agenda/GrupoDeOpcoes'
import { Carregando, ErroAoCarregar, Esqueleto, Vazio } from '@/components/estado/Estados'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { FORMAS_DE_PAGAMENTO, hojeEmRecife, mensagemAmigavel } from '@/lib/agenda'
import {
  descreverPeriodo,
  formatarData,
  formatarDiaMes,
  formatarDiaPorExtenso,
  formatarMinutos,
  formatarReais,
  MAXIMO_DE_DIAS,
  periodoDoAtalho,
  porcentagem,
  useRelatorio,
  validarPeriodo,
  type Atalho,
  type Periodo,
  type Relatorio,
  type Tempo,
} from '@/lib/relatorios'
import { cn } from '@/lib/utils'

const ATALHOS: { valor: Atalho; nome: string }[] = [
  { valor: 'hoje', nome: 'Hoje' },
  { valor: '7', nome: 'Últimos 7 dias' },
  { valor: '30', nome: 'Últimos 30 dias' },
  { valor: 'personalizado', nome: 'Personalizado' },
]

const NOME_DA_FORMA = Object.fromEntries(FORMAS_DE_PAGAMENTO.map((f) => [f.valor, f.nome]))

const CARTAO = 'rounded-xl border bg-card p-4 shadow-sm sm:p-5'

// --- Período ----------------------------------------------------------------------------------

function SeletorDePeriodo({
  hoje,
  atalho,
  personalizado,
  aoMudarAtalho,
  aoMudarPersonalizado,
  erro,
}: {
  hoje: string
  atalho: Atalho
  personalizado: Periodo
  aoMudarAtalho: (atalho: Atalho) => void
  aoMudarPersonalizado: (periodo: Periodo) => void
  erro: string | null
}) {
  const id = useId()
  const idErro = `${id}-erro`
  return (
    <div className="space-y-3">
      <GrupoDeOpcoes
        id={`${id}-atalho`}
        nome={`${id}-atalho`}
        legenda="Período"
        valor={atalho}
        aoMudar={(valor) => aoMudarAtalho(valor as Atalho)}
        opcoes={ATALHOS.map((a) => ({
          valor: a.valor,
          conteudo: <span className="flex w-full items-center justify-center pr-3 text-center font-medium">{a.nome}</span>,
        }))}
        className="grid-cols-2 sm:grid-cols-4"
      />
      {atalho === 'personalizado' && (
        <div className="space-y-1.5">
          <div className="grid grid-cols-2 gap-3 sm:max-w-md">
            {(['de', 'ate'] as const).map((campo) => (
              <div key={campo} className="space-y-1.5">
                <Label htmlFor={`${id}-${campo}`} className="text-sm font-semibold">
                  {campo === 'de' ? 'De' : 'Até'}
                </Label>
                <Input
                  id={`${id}-${campo}`}
                  type="date"
                  max={hoje}
                  value={personalizado[campo]}
                  onChange={(e) => aoMudarPersonalizado({ ...personalizado, [campo]: e.target.value })}
                  aria-invalid={erro ? true : undefined}
                  aria-describedby={erro ? `${id}-dica ${idErro}` : `${id}-dica`}
                  className="numeros"
                />
              </div>
            ))}
          </div>
          <p id={`${id}-dica`} className="text-sm text-muted-foreground">
            Até {MAXIMO_DE_DIAS} dias.
          </p>
          <p id={idErro} aria-live="polite" className="text-sm font-medium text-destructive empty:hidden">
            {erro}
          </p>
        </div>
      )}
    </div>
  )
}

// --- Números principais --------------------------------------------------------------------

function Indicadores({ totais }: { totais: Relatorio['totais'] }) {
  const itens = [
    { rotulo: 'Faturamento', valor: formatarReais(totais.faturamento_centavos), dica: 'Soma dos carros entregues' },
    { rotulo: 'Atendimentos', valor: String(totais.atendimentos), dica: 'Carros entregues' },
    { rotulo: 'Ticket médio', valor: formatarReais(totais.ticket_medio_centavos), dica: 'Faturamento ÷ atendimentos' },
  ]
  return (
    // No celular o faturamento ocupa a linha toda e os outros dois dividem a de baixo.
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3">
      {itens.map((item, i) => (
        <div key={item.rotulo} className={cn(CARTAO, 'flex flex-col gap-0.5', i === 0 && 'col-span-2 sm:col-span-1')}>
          <dt className="text-sm font-medium text-muted-foreground">{item.rotulo}</dt>
          <dd
            className={cn(
              'numeros leading-tight font-bold tracking-tight',
              i === 0 ? 'text-[1.75rem]' : 'text-[1.375rem] sm:text-[1.75rem]',
            )}
          >
            {item.valor}
          </dd>
          <dd className="text-sm text-muted-foreground">{item.dica}</dd>
        </div>
      ))}
    </dl>
  )
}

// --- Gráfico por dia -----------------------------------------------------------------------

/** O topo do eixo: o próximo valor "redondo" acima do maior dia (R$ 590 → R$ 600; metade, R$ 300). */
function topoDoEixo(maiorCentavos: number): number {
  const reais = Math.max(maiorCentavos / 100, 1)
  const ordem = 10 ** Math.floor(Math.log10(reais))
  const passo = [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find((m) => m * ordem >= reais) ?? 10
  return passo * ordem * 100
}

function resumoDoGrafico(dias: Relatorio['por_dia']): string {
  const maior = dias.reduce((a, b) => (b.faturamento_centavos > a.faturamento_centavos ? b : a))
  const vazios = dias.filter((d) => d.atendimentos === 0).length
  const partes = [`Melhor dia: ${formatarDiaMes(maior.data)}, com ${formatarReais(maior.faturamento_centavos)}.`]
  if (vazios) partes.push(vazios === 1 ? '1 dia sem atendimento.' : `${vazios} dias sem atendimento.`)
  return partes.join(' ')
}

function GraficoPorDia({ relatorio }: { relatorio: Relatorio }) {
  const id = useId()
  const dias = relatorio.por_dia
  const topo = topoDoEixo(Math.max(...dias.map((d) => d.faturamento_centavos)))
  const resumo = resumoDoGrafico(dias)
  // Coordenadas do SVG: cada dia ocupa 10 unidades; a barra, 7. A altura útil é 100.
  const largura = dias.length * 10
  const linhas = [1, 0.5]
  // Até 7 dias, todos; mais que isso, um por semana e o último (sem encostar no penúltimo).
  const ultimo = dias.length - 1
  const rotulosX =
    dias.length <= 7 ? dias : dias.filter((_, i) => i === ultimo || (i % 7 === 0 && ultimo - i >= 4))

  return (
    <section aria-labelledby={`${id}-titulo`} className={cn(CARTAO, 'space-y-3')}>
      <div>
        <h3 id={`${id}-titulo`} className="text-lg font-bold tracking-tight">
          Faturamento por dia
        </h3>
        <p id={`${id}-resumo`} className="text-sm text-muted-foreground">
          {resumo}
        </p>
      </div>
      <div className="grid grid-cols-[auto_1fr] gap-x-2">
        {/* Eixo Y em HTML: o texto não se deforma com a largura do SVG. */}
        <div aria-hidden="true" className="numeros flex h-40 flex-col justify-between text-right text-xs text-muted-foreground">
          <span className="-translate-y-1/2">{formatarReais(topo).replace(',00', '')}</span>
          <span>{formatarReais(topo / 2).replace(',00', '')}</span>
          <span className="translate-y-1/2">R$ 0</span>
        </div>
        <svg
          role="img"
          aria-labelledby={`${id}-titulo`}
          aria-describedby={`${id}-resumo`}
          viewBox={`0 0 ${largura} 100`}
          preserveAspectRatio="none"
          className="h-40 w-full overflow-visible"
        >
          {linhas.map((y) => (
            <line
              key={y}
              x1={0}
              x2={largura}
              y1={100 - y * 100}
              y2={100 - y * 100}
              className="stroke-border"
              strokeDasharray="2 2"
              vectorEffect="non-scaling-stroke"
            />
          ))}
          <line x1={0} x2={largura} y1={100} y2={100} className="stroke-input" vectorEffect="non-scaling-stroke" />
          {dias.map((d, i) => {
            const altura = (d.faturamento_centavos / topo) * 100
            return (
              <rect
                key={d.data}
                x={i * 10 + 1.5}
                width={7}
                y={100 - altura}
                height={altura}
                rx={0.8}
                className="fill-primary"
              >
                <title>{`${formatarDiaMes(d.data)}: ${formatarReais(d.faturamento_centavos)} (${d.atendimentos} ${d.atendimentos === 1 ? 'atendimento' : 'atendimentos'})`}</title>
              </rect>
            )
          })}
        </svg>
        <span />
        <div aria-hidden="true" className="numeros relative mt-1 h-4 text-xs text-muted-foreground">
          {rotulosX.map((d) => {
            const i = dias.indexOf(d)
            return (
              <span
                key={d.data}
                className="absolute -translate-x-1/2 whitespace-nowrap"
                style={{ left: `${((i * 10 + 5) / largura) * 100}%` }}
              >
                {formatarDiaMes(d.data)}
              </span>
            )
          })}
        </div>
      </div>
      <details className="group border-t pt-1">
        <summary className="flex min-h-toque cursor-pointer items-center font-medium text-primary">
          Ver os valores de cada dia
        </summary>
        <Tabela
          legenda="Faturamento e atendimentos de cada dia"
          colunas={['Dia', 'Atendimentos', 'Faturamento']}
          linhas={dias.map((d) => ({
            chave: d.data,
            celulas: [
              <span key="dia">
                {formatarData(d.data)}
                <span className="sr-only"> ({formatarDiaPorExtenso(d.data)})</span>
              </span>,
              String(d.atendimentos),
              formatarReais(d.faturamento_centavos),
            ],
          }))}
        />
      </details>
    </section>
  )
}

// --- Tabelas e tempos ----------------------------------------------------------------------

function Tabela({
  legenda,
  colunas,
  linhas,
  legendaVisivel = false,
}: {
  legenda: string
  colunas: string[]
  linhas: { chave: string | number; celulas: ReactNode[] }[]
  legendaVisivel?: boolean
}) {
  return (
    <table className="w-full text-left">
      <caption className={legendaVisivel ? 'mb-2 text-left font-semibold' : 'sr-only'}>{legenda}</caption>
      <thead>
        <tr className="border-b text-sm text-muted-foreground">
          {colunas.map((c, i) => (
            <th key={c} scope="col" className={cn('py-2 font-medium', i > 0 && 'pl-3 text-right')}>
              {c}
            </th>
          ))}
        </tr>
      </thead>
      <tbody className="divide-y">
        {linhas.map((linha) => (
          <tr key={linha.chave}>
            {linha.celulas.map((celula, i) =>
              i === 0 ? (
                <th key={i} scope="row" className="py-2.5 pr-2 font-medium">
                  {celula}
                </th>
              ) : (
                <td key={i} className="numeros py-2.5 pl-3 text-right whitespace-nowrap">
                  {celula}
                </td>
              ),
            )}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function Bloco({ titulo, children, className }: { titulo: string; children: ReactNode; className?: string }) {
  const id = useId()
  return (
    <section aria-labelledby={id} className={cn(CARTAO, 'space-y-2', className)}>
      <h3 id={id} className="text-lg font-bold tracking-tight">
        {titulo}
      </h3>
      {children}
    </section>
  )
}

function PorTipo({ relatorio }: { relatorio: Relatorio }) {
  const total = relatorio.totais.faturamento_centavos
  return (
    <Bloco titulo="Por tipo de lavagem">
      <Tabela
        legenda="Atendimentos e faturamento por tipo de lavagem"
        colunas={['Tipo', 'Qtd.', 'Valor']}
        linhas={relatorio.por_tipo.map((t) => ({
          chave: t.servico_id,
          celulas: [
            t.nome,
            String(t.atendimentos),
            <span key="valor" className="flex flex-col items-end">
              {formatarReais(t.faturamento_centavos)}
              <span className="text-sm text-muted-foreground">{porcentagem(t.faturamento_centavos, total)}</span>
            </span>,
          ],
        }))}
      />
    </Bloco>
  )
}

function PorForma({ relatorio }: { relatorio: Relatorio }) {
  const total = relatorio.totais.faturamento_centavos
  return (
    <Bloco titulo="Por forma de pagamento">
      <Tabela
        legenda="Atendimentos e faturamento por forma de pagamento"
        colunas={['Forma', 'Qtd.', 'Valor']}
        linhas={relatorio.por_forma.map((f) => ({
          chave: f.forma,
          celulas: [
            NOME_DA_FORMA[f.forma],
            String(f.atendimentos),
            <span key="valor" className={cn('flex flex-col items-end', f.atendimentos === 0 && 'text-muted-foreground')}>
              {formatarReais(f.faturamento_centavos)}
              <span className="text-sm text-muted-foreground">{porcentagem(f.faturamento_centavos, total)}</span>
            </span>,
          ],
        }))}
      />
    </Bloco>
  )
}

function PorOperador({ relatorio }: { relatorio: Relatorio }) {
  return (
    <Bloco titulo="Por operador">
      {relatorio.por_operador.length ? (
        <Tabela
          legenda="Lavagens que cada pessoa iniciou e concluiu"
          colunas={['Pessoa', 'Iniciou', 'Concluiu']}
          linhas={relatorio.por_operador.map((o) => ({
            chave: o.usuario_id,
            celulas: [o.nome, String(o.iniciados), String(o.concluidos)],
          }))}
        />
      ) : (
        <p className="text-muted-foreground">Ninguém da equipe registrou início ou conclusão neste período.</p>
      )}
      <p className="text-sm text-muted-foreground">Conta os carros entregues no período.</p>
    </Bloco>
  )
}

const TEMPOS: { chave: keyof Relatorio['tempos_min']; nome: string; dica: string }[] = [
  { chave: 'espera', nome: 'Espera na fila', dica: 'da chegada ao início da lavagem' },
  { chave: 'lavagem', nome: 'Lavagem', dica: 'do início à conclusão' },
  { chave: 'permanencia', nome: 'Permanência', dica: 'da chegada à entrega' },
]

function Tempos({ relatorio }: { relatorio: Relatorio }) {
  const id = useId()
  return (
    <Bloco titulo="Tempos">
      <dl className="grid gap-3 sm:grid-cols-3">
        {TEMPOS.map(({ chave, nome, dica }) => {
          const tempo: Tempo = relatorio.tempos_min[chave]
          return (
            // No celular, uma linha (nome à esquerda, números à direita); a partir de sm, colunas.
            <div
              key={chave}
              className="grid grid-cols-[1fr_auto] items-start gap-x-3 rounded-lg bg-muted/60 p-3 sm:grid-cols-1"
            >
              <dt className="row-span-2">
                <span className="font-semibold">{nome}</span>
                <span className="block text-sm text-muted-foreground">{dica}</span>
              </dt>
              <dd className="text-right sm:mt-2 sm:text-left">
                <span className="numeros block text-2xl leading-tight font-bold">{formatarMinutos(tempo.mediana)}</span>
                <span className="text-sm font-medium">tempo típico</span>
              </dd>
              <dd className="numeros col-start-2 text-right text-sm text-muted-foreground sm:col-start-1 sm:text-left">
                média: {formatarMinutos(tempo.media)}
              </dd>
            </div>
          )
        })}
      </dl>
      <p id={`${id}-dica`} className="flex items-start gap-2 text-sm text-muted-foreground">
        <Info aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
        <span>
          O tempo típico é a mediana: metade dos carros leva menos que isso. Ele não é distorcido por casos extremos,
          como um carro que fica para o dia seguinte; a média é.
        </span>
      </p>
    </Bloco>
  )
}

// --- A aba ---------------------------------------------------------------------------------

export function AbaFinancas() {
  const hoje = hojeEmRecife()
  const [atalho, setAtalho] = useState<Atalho>('hoje')
  const [personalizado, setPersonalizado] = useState<Periodo>(() => periodoDoAtalho('7', hoje))
  const erroDoPeriodo = atalho === 'personalizado' ? validarPeriodo(personalizado) : null
  const periodo = atalho === 'personalizado' ? (erroDoPeriodo ? null : personalizado) : periodoDoAtalho(atalho, hoje)
  const relatorio = useRelatorio(periodo)
  const dados = relatorio.data
  // Números de outro período na tela: chegando os novos, ou o personalizado está inválido.
  const antigos = relatorio.isPlaceholderData
  const atualizando = antigos && relatorio.isFetching

  let conteudo: ReactNode
  if (relatorio.isPending) {
    conteudo = periodo ? (
      <Carregando rotulo="Carregando o relatório…">
        <div className="grid gap-3 sm:grid-cols-3">
          <Esqueleto className="h-28" />
          <Esqueleto className="h-28" />
          <Esqueleto className="h-28" />
        </div>
        <Esqueleto className="h-64" />
      </Carregando>
    ) : null
  } else if (relatorio.isError) {
    conteudo = (
      <ErroAoCarregar
        mensagem={`Não deu para carregar o relatório. ${mensagemAmigavel(relatorio.error)}`}
        aoTentarDeNovo={() => void relatorio.refetch()}
        tentando={relatorio.isFetching}
      />
    )
  } else if (dados && dados.totais.atendimentos === 0) {
    conteudo = (
      <Vazio
        titulo="Nenhum atendimento neste período"
        texto="Os números aparecem quando um carro é entregue. Escolha outro período para ver os anteriores."
      />
    )
  } else if (dados) {
    conteudo = (
      <div className={cn('space-y-4 transition-opacity', antigos && 'opacity-60')}>
        <Indicadores totais={dados.totais} />
        {dados.por_dia.length > 1 && <GraficoPorDia relatorio={dados} />}
        <Tempos relatorio={dados} />
        <div className="grid gap-4 lg:grid-cols-2">
          <PorTipo relatorio={dados} />
          <PorForma relatorio={dados} />
        </div>
        <PorOperador relatorio={dados} />
      </div>
    )
  }

  return (
    <section aria-labelledby="titulo-financas" className="space-y-5">
      <div className="space-y-1">
        <h2 id="titulo-financas" className="text-xl font-bold tracking-tight">
          Finanças
        </h2>
        <p className="text-muted-foreground">Conta os carros entregues, pelo dia da entrega.</p>
      </div>
      <SeletorDePeriodo
        hoje={hoje}
        atalho={atalho}
        personalizado={personalizado}
        aoMudarAtalho={setAtalho}
        aoMudarPersonalizado={setPersonalizado}
        erro={erroDoPeriodo}
      />
      {/* O período mostrado é o que chegou da API: com a troca em andamento, diz "Atualizando…". */}
      <p role="status" className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
        {dados && !relatorio.isError && (
          <>
            <CalendarRange aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
            <span>
              <span className="font-semibold">{descreverPeriodo(dados)}</span>
            </span>
            {atualizando && <span className="text-muted-foreground">· Atualizando…</span>}
          </>
        )}
      </p>
      {conteudo}
      <p className="flex items-start gap-2 text-sm text-muted-foreground">
        <ReceiptText aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
        <span>O valor de cada atendimento é o preço gravado quando ele foi agendado ou registrado no balcão.</span>
      </p>
    </section>
  )
}
