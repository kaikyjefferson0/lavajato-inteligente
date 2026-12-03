/**
 * Aba Histórico do /admin (seção 14): atendimentos passados com filtros e paginação no servidor
 * (GET /historico/atendimentos) e o detalhe de cada um com a linha do tempo.
 *
 * Tabela a partir de 768 px; no celular, uma lista de cartões com as mesmas informações. A lista de
 * outro filtro ou página fica esmaecida até chegar a nova (sem piscar).
 */
import { useQuery, type UseQueryResult } from '@tanstack/react-query'
import { ArrowRight, ChevronLeft, ChevronRight, History, Search, Undo2, X } from 'lucide-react'
import { useEffect, useId, useState, type ReactNode } from 'react'
import { DadosDoCarro } from '@/components/atendimento/Partes'
import { Carregando, ErroAoCarregar, Esqueleto, Vazio } from '@/components/estado/Estados'
import { SeletorDePeriodo } from '@/components/periodo/SeletorDePeriodo'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { api } from '@/lib/api'
import {
  FORMAS_DE_PAGAMENTO,
  formatarPreco,
  horaEmRecife,
  mensagemAmigavel,
  NOME_DO_STATUS,
  useServicos,
  type Atendimento,
  type StatusAtendimento,
  type StatusDoAviso,
  type TipoDeAviso,
} from '@/lib/agenda'
import type { Usuario } from '@/lib/auth'
import {
  descreverEvento,
  diaEHora,
  FILTRO_VAZIO,
  NOME_DO_AVISO,
  TEXTO_DO_STATUS_DO_AVISO,
  nomeDaMudanca,
  totalDePaginas,
  useAtendimentoComHistorico,
  useAvisos,
  useHistoricoDeAtendimentos,
  useMudancasDeConfiguracao,
  valorDaMudanca,
  type AtendimentoComHistorico,
  type FiltroDeAtendimentos,
  type FiltroDeAvisos,
  type MudancaDeConfiguracao,
  type Pagina,
} from '@/lib/historico'
import { formatarDiaMes, usePeriodo } from '@/lib/relatorios'
import { cn } from '@/lib/utils'

const TODOS = 'todos'
const CARTAO = 'rounded-xl border bg-card p-4 shadow-sm'
const STATUS: StatusAtendimento[] = ['entregue', 'concluido', 'em_lavagem', 'aguardando', 'agendado', 'cancelado', 'nao_compareceu']
const NOME_DA_FORMA = Object.fromEntries(FORMAS_DE_PAGAMENTO.map((f) => [f.valor, f.nome])) as Record<string, string>

// --- Peças ------------------------------------------------------------------------------------

/** O status com a cor do significado (texto sempre presente; a cor só reforça). */
export function SeloDoStatus({ status }: { status: StatusAtendimento }) {
  const variante =
    status === 'entregue'
      ? 'sucesso'
      : status === 'cancelado' || status === 'nao_compareceu'
        ? 'destructive'
        : status === 'concluido'
          ? 'info'
          : 'secondary'
  return <Badge variant={variante}>{NOME_DO_STATUS[status]}</Badge>
}

/** Quando: "10/03 · 08:30" pela chegada, o horário marcado ou a criação. */
function quando(a: Atendimento): { dia: string; hora: string | null } {
  const hora = a.chegada_em ? horaEmRecife(a.chegada_em) : a.horario_agendado
  return { dia: formatarDiaMes(a.data_agendada), hora }
}

/** Busca que só pede à API depois de 300 ms sem digitar. */
function useAtrasado<T>(valor: T, ms = 300): T {
  const [atrasado, setAtrasado] = useState(valor)
  useEffect(() => {
    const espera = setTimeout(() => setAtrasado(valor), ms)
    return () => clearTimeout(espera)
  }, [valor, ms])
  return atrasado
}

function useEquipe() {
  return useQuery({
    queryKey: ['usuarios', 'equipe'],
    queryFn: async () => {
      const [operadores, admins] = await Promise.all([
        api.get<{ itens: Usuario[] }>('/usuarios?papel=operador'),
        api.get<{ itens: Usuario[] }>('/usuarios?papel=admin'),
      ])
      return [...operadores.itens, ...admins.itens].sort((a, b) => a.nome.localeCompare(b.nome, 'pt-BR'))
    },
    staleTime: 5 * 60_000,
  })
}

function Escolha({
  id,
  rotulo,
  valor,
  aoMudar,
  opcoes,
  todos,
}: {
  id: string
  rotulo: string
  valor: string
  aoMudar: (valor: string) => void
  opcoes: { valor: string; nome: string }[]
  todos: string
}) {
  return (
    <div className="min-w-0 space-y-1.5">
      <Label htmlFor={id} className="text-sm font-semibold">
        {rotulo}
      </Label>
      <Select value={valor} onValueChange={aoMudar}>
        <SelectTrigger id={id} className="h-11 w-full">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={TODOS}>{todos}</SelectItem>
          {opcoes.map((o) => (
            <SelectItem key={o.valor} value={o.valor}>
              {o.nome}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  )
}

// --- Filtros ----------------------------------------------------------------------------------

function Filtros({
  filtro,
  aoMudar,
}: {
  filtro: FiltroDeAtendimentos
  aoMudar: (filtro: FiltroDeAtendimentos) => void
}) {
  const id = useId()
  const servicos = useServicos()
  const equipe = useEquipe()
  const ativo = filtro.status.length > 0 || filtro.servicoId !== null || filtro.operadorId !== null || filtro.busca !== ''
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-[minmax(0,1.4fr)_repeat(3,minmax(0,1fr))_auto] lg:items-end">
      <div className="min-w-0 space-y-1.5 sm:col-span-2 lg:col-span-1">
        <Label htmlFor={`${id}-busca`} className="text-sm font-semibold">
          Buscar placa ou nome
        </Label>
        <div className="relative">
          <Search aria-hidden="true" className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            id={`${id}-busca`}
            type="search"
            autoComplete="off"
            value={filtro.busca}
            maxLength={60}
            onChange={(e) => aoMudar({ ...filtro, busca: e.target.value })}
            className="h-11 pl-9"
          />
        </div>
      </div>
      <Escolha
        id={`${id}-status`}
        rotulo="Status"
        todos="Todos os status"
        valor={filtro.status[0] ?? TODOS}
        aoMudar={(v) => aoMudar({ ...filtro, status: v === TODOS ? [] : [v as StatusAtendimento] })}
        opcoes={STATUS.map((s) => ({ valor: s, nome: NOME_DO_STATUS[s] }))}
      />
      <Escolha
        id={`${id}-tipo`}
        rotulo="Tipo de lavagem"
        todos="Todos os tipos"
        valor={filtro.servicoId === null ? TODOS : String(filtro.servicoId)}
        aoMudar={(v) => aoMudar({ ...filtro, servicoId: v === TODOS ? null : Number(v) })}
        opcoes={(servicos.data ?? []).map((s) => ({ valor: String(s.id), nome: s.nome }))}
      />
      <Escolha
        id={`${id}-operador`}
        rotulo="Operador"
        todos="Toda a equipe"
        valor={filtro.operadorId === null ? TODOS : String(filtro.operadorId)}
        aoMudar={(v) => aoMudar({ ...filtro, operadorId: v === TODOS ? null : Number(v) })}
        opcoes={(equipe.data ?? []).map((u) => ({ valor: String(u.id), nome: u.nome }))}
      />
      <Button
        variant="ghost"
        className={cn('h-11 sm:col-span-2 lg:col-span-1', !ativo && 'invisible')}
        onClick={() => aoMudar(FILTRO_VAZIO)}
        aria-hidden={!ativo || undefined}
        tabIndex={ativo ? undefined : -1}
      >
        <X aria-hidden="true" className="size-4" />
        Limpar filtros
      </Button>
    </div>
  )
}

// --- Lista ------------------------------------------------------------------------------------

function BotaoDetalhes({ a, aoAbrir }: { a: Atendimento; aoAbrir: (id: number) => void }) {
  return (
    <Button
      variant="outline"
      size="sm"
      className="h-11 sm:h-9"
      onClick={() => aoAbrir(a.id)}
      aria-label={`Linha do tempo de ${a.nome_cliente}, ${a.placa}`}
    >
      <History aria-hidden="true" className="size-4" />
      Linha do tempo
    </Button>
  )
}

function Valor({ a }: { a: Atendimento }) {
  if (a.preco_centavos === null) return null
  return (
    <span className="numeros whitespace-nowrap">
      {formatarPreco(a.preco_centavos)}
      {a.forma_pagamento && (
        <span className="block text-sm text-muted-foreground">{NOME_DA_FORMA[a.forma_pagamento]}</span>
      )}
    </span>
  )
}

function Tabela({ itens, aoAbrir }: { itens: Atendimento[]; aoAbrir: (id: number) => void }) {
  return (
    <div className={cn(CARTAO, 'hidden p-0 md:block')}>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead className="w-24 pl-4">Quando</TableHead>
            <TableHead>Cliente</TableHead>
            <TableHead>Carro</TableHead>
            <TableHead>Status</TableHead>
            <TableHead className="text-right">Valor</TableHead>
            <TableHead className="pr-4 text-right">
              <span className="sr-only">Ações</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {itens.map((a) => {
            const q = quando(a)
            return (
              <TableRow key={a.id}>
                <TableCell className="numeros pl-4 align-top">
                  {q.dia}
                  {q.hora && <span className="block text-muted-foreground">{q.hora}</span>}
                </TableCell>
                <TableCell className="align-top font-semibold whitespace-normal">
                  {a.nome_cliente}
                  {a.origem === 'balcao' && <span className="block text-sm font-normal text-muted-foreground">Balcão</span>}
                </TableCell>
                <TableCell className="align-top whitespace-normal">
                  <span className="numeros font-semibold">{a.placa}</span>
                  <span className="block text-muted-foreground">
                    {a.modelo} · {a.servico_nome}
                  </span>
                </TableCell>
                <TableCell className="align-top">
                  <SeloDoStatus status={a.status} />
                </TableCell>
                <TableCell className="text-right align-top">
                  <Valor a={a} />
                </TableCell>
                <TableCell className="pr-4 text-right align-top">
                  <BotaoDetalhes a={a} aoAbrir={aoAbrir} />
                </TableCell>
              </TableRow>
            )
          })}
        </TableBody>
      </Table>
    </div>
  )
}

function Cartoes({ itens, aoAbrir }: { itens: Atendimento[]; aoAbrir: (id: number) => void }) {
  return (
    <ul className="space-y-3 md:hidden">
      {itens.map((a) => {
        const q = quando(a)
        return (
          <li key={a.id} className={cn(CARTAO, 'space-y-2')}>
            <div className="flex items-start justify-between gap-3">
              <p className="min-w-0 font-semibold">{a.nome_cliente}</p>
              <SeloDoStatus status={a.status} />
            </div>
            <DadosDoCarro atendimento={a} />
            <div className="flex items-end justify-between gap-3">
              <p className="numeros text-sm text-muted-foreground">
                {q.dia}
                {q.hora && ` · ${q.hora}`}
                {a.origem === 'balcao' && ' · Balcão'}
              </p>
              <Valor a={a} />
            </div>
            <BotaoDetalhes a={a} aoAbrir={aoAbrir} />
          </li>
        )
      })}
    </ul>
  )
}

function Paginacao({
  pagina,
  paginas,
  aoMudar,
}: {
  pagina: number
  paginas: number
  aoMudar: (pagina: number) => void
}) {
  if (paginas <= 1) return null
  return (
    <nav aria-label="Páginas do histórico" className="flex items-center justify-between gap-3">
      <Button variant="outline" className="h-11" disabled={pagina <= 1} onClick={() => aoMudar(pagina - 1)}>
        <ChevronLeft aria-hidden="true" className="size-4" />
        Anterior
      </Button>
      <p className="numeros text-sm text-muted-foreground">
        Página {pagina} de {paginas}
      </p>
      <Button variant="outline" className="h-11" disabled={pagina >= paginas} onClick={() => aoMudar(pagina + 1)}>
        Próxima
        <ChevronRight aria-hidden="true" className="size-4" />
      </Button>
    </nav>
  )
}

// --- Detalhe e linha do tempo -----------------------------------------------------------------

type ItemDaLinha = { em: string; chave: string; conteudo: ReactNode; desfeito: boolean }

function itensDaLinha(a: AtendimentoComHistorico): ItemDaLinha[] {
  const eventos: ItemDaLinha[] = a.eventos.map((e) => {
    const passo = descreverEvento(e)
    return {
      em: e.em,
      chave: `e${e.id}`,
      desfeito: passo.desfeito,
      conteudo: (
        <>
          <p className="font-medium">
            {passo.texto}
            {passo.desfeito && (
              <Badge variant="alerta" className="ml-2 align-middle">
                <Undo2 aria-hidden="true" />
                Desfeito
              </Badge>
            )}
          </p>
          <p className="text-sm text-muted-foreground">
            {e.usuario ? e.usuario.nome : 'Sistema'}
            {passo.detalhe && ` · ${passo.detalhe}`}
          </p>
        </>
      ),
    }
  })
  const avisos: ItemDaLinha[] = a.avisos.map((n) => ({
    em: n.criado_em,
    chave: `n${n.id}`,
    desfeito: false,
    conteudo: (
      <>
        <p className="font-medium">
          Aviso pelo WhatsApp: {NOME_DO_AVISO[n.tipo]}
          <span className="text-muted-foreground"> · {TEXTO_DO_STATUS_DO_AVISO[n.status]}</span>
        </p>
        {n.erro && <p className="text-sm text-muted-foreground">{n.erro}</p>}
      </>
    ),
  }))
  return [...eventos, ...avisos].sort((x, y) => x.em.localeCompare(y.em))
}

function Resumo({ a }: { a: AtendimentoComHistorico }) {
  const linhas: [string, ReactNode][] = [
    ['Tipo', a.servico_nome],
    ['Carro', `${a.modelo} · ${a.placa}`],
    ['Origem', a.origem === 'balcao' ? 'Balcão' : `App, marcado para ${formatarDiaMes(a.data_agendada)} às ${a.horario_agendado}`],
    ['Valor', a.preco_centavos === null ? '—' : formatarPreco(a.preco_centavos)],
    ['Pagamento', a.forma_pagamento ? NOME_DA_FORMA[a.forma_pagamento] : '—'],
  ]
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5">
      {linhas.map(([rotulo, valor]) => (
        <div key={rotulo} className="contents">
          <dt className="text-muted-foreground">{rotulo}</dt>
          <dd className="numeros min-w-0 font-medium">{valor}</dd>
        </div>
      ))}
    </dl>
  )
}

function Detalhe({ id, aoFechar }: { id: number | null; aoFechar: () => void }) {
  const detalhe = useAtendimentoComHistorico(id)
  const a = detalhe.data
  return (
    <Dialog open={id !== null} onOpenChange={(aberto) => !aberto && aoFechar()}>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-lg">
        <DialogHeader className="text-left">
          <DialogTitle>{a ? `${a.nome_cliente} · ${a.placa}` : 'Linha do tempo'}</DialogTitle>
          <DialogDescription>
            {a ? (
              <span className="inline-flex flex-wrap items-center gap-2">
                <SeloDoStatus status={a.status} /> {formatarDiaMes(a.data_agendada)}
              </span>
            ) : (
              'Carregando o atendimento…'
            )}
          </DialogDescription>
        </DialogHeader>
        {detalhe.isPending ? (
          <Carregando rotulo="Carregando a linha do tempo…">
            <Esqueleto className="h-24" />
            <Esqueleto className="h-40" />
          </Carregando>
        ) : detalhe.isError ? (
          <ErroAoCarregar
            mensagem={`Não deu para carregar o atendimento. ${mensagemAmigavel(detalhe.error)}`}
            aoTentarDeNovo={() => void detalhe.refetch()}
            tentando={detalhe.isFetching}
          />
        ) : a ? (
          <div className="space-y-5">
            <Resumo a={a} />
            <section aria-labelledby="titulo-linha-do-tempo" className="space-y-3">
              <h3 id="titulo-linha-do-tempo" className="font-bold">
                Linha do tempo
              </h3>
              <ol className="relative space-y-4 border-l-2 border-border pl-5">
                {itensDaLinha(a).map((item) => (
                  <li key={item.chave} className="relative">
                    <span
                      aria-hidden="true"
                      className={cn(
                        'absolute top-1.5 -left-[1.6rem] size-3 rounded-full border-2 border-card',
                        item.desfeito ? 'bg-warning' : 'bg-primary',
                      )}
                    />
                    <p className="numeros text-sm text-muted-foreground">{diaEHora(item.em)}</p>
                    {item.conteudo}
                  </li>
                ))}
              </ol>
            </section>
          </div>
        ) : null}
      </DialogContent>
    </Dialog>
  )
}

// --- Seção Atendimentos -----------------------------------------------------------------------

function AtendimentosPassados() {
  const escolha = usePeriodo('7')
  const [filtro, setFiltro] = useState<FiltroDeAtendimentos>(FILTRO_VAZIO)
  const [pagina, setPagina] = useState(1)
  const [aberto, setAberto] = useState<number | null>(null)
  const busca = useAtrasado(filtro.busca)
  const lista = useHistoricoDeAtendimentos(escolha.periodo, { ...filtro, busca }, pagina)

  // Outro período ou filtro: volta para a primeira página.
  const chaveDoFiltro = JSON.stringify([escolha.periodo, filtro.status, filtro.servicoId, filtro.operadorId, busca])
  const [ultimaChave, setUltimaChave] = useState(chaveDoFiltro)
  if (ultimaChave !== chaveDoFiltro) {
    setUltimaChave(chaveDoFiltro)
    setPagina(1)
  }

  const filtrando = filtro.status.length > 0 || filtro.servicoId !== null || filtro.operadorId !== null || busca !== ''

  return (
    <section aria-labelledby="titulo-historico-atendimentos" className="space-y-4">
      <h3 id="titulo-historico-atendimentos" className="sr-only">
        Atendimentos
      </h3>
      <SeletorDePeriodo {...escolha} />
      <Filtros filtro={filtro} aoMudar={setFiltro} />
      <ListaPaginada
        consulta={lista}
        semPeriodo={!escolha.periodo}
        contagem={(n) => (n === 1 ? '1 atendimento' : `${n} atendimentos`)}
        rotuloCarregando="Carregando o histórico…"
        erro="Não deu para carregar o histórico."
        vazio={
          <Vazio
            titulo="Nenhum atendimento encontrado"
            texto={filtrando ? 'Nenhum atendimento passa nesses filtros no período.' : 'Não houve atendimentos neste período.'}
            acao={
              filtrando ? (
                <Button variant="outline" onClick={() => setFiltro(FILTRO_VAZIO)}>
                  Limpar filtros
                </Button>
              ) : undefined
            }
          />
        }
        aoMudarPagina={setPagina}
      >
        {(itens) => (
          <>
            <Tabela itens={itens} aoAbrir={setAberto} />
            <Cartoes itens={itens} aoAbrir={setAberto} />
          </>
        )}
      </ListaPaginada>
      <Detalhe id={aberto} aoFechar={() => setAberto(null)} />
    </section>
  )
}

// --- Mudanças de configuração ----------------------------------------------------------------

function Quem({ usuario, motivo }: { usuario: { nome: string } | null; motivo?: string | null }) {
  if (usuario) return <>{usuario.nome}</>
  return (
    <>
      Sistema
      {motivo && <span className="block text-sm text-muted-foreground">{motivo}</span>}
    </>
  )
}

function DeParaValores({ m }: { m: MudancaDeConfiguracao }) {
  return (
    <span className="numeros">
      <span className="text-muted-foreground">{valorDaMudanca(m, m.valor_anterior)}</span>
      <ArrowRight aria-label="para" className="mx-1.5 inline size-4 align-[-0.15em] text-muted-foreground" />
      <span className="font-semibold">{valorDaMudanca(m, m.valor_novo)}</span>
    </span>
  )
}

function MudancasDeConfiguracao() {
  const escolha = usePeriodo('30')
  const [pagina, setPagina] = useState(1)
  const lista = useMudancasDeConfiguracao(escolha.periodo, pagina)
  const chave = JSON.stringify(escolha.periodo)
  const [ultima, setUltima] = useState(chave)
  if (ultima !== chave) {
    setUltima(chave)
    setPagina(1)
  }
  return (
    <section aria-labelledby="titulo-historico-configuracoes" className="space-y-4">
      <h3 id="titulo-historico-configuracoes" className="sr-only">
        Mudanças de configuração
      </h3>
      <SeletorDePeriodo {...escolha} />
      <ListaPaginada
        consulta={lista}
        semPeriodo={!escolha.periodo}
        contagem={(n) => (n === 1 ? '1 mudança' : `${n} mudanças`)}
        rotuloCarregando="Carregando as mudanças…"
        erro="Não deu para carregar as mudanças."
        vazio={<Vazio titulo="Nenhuma mudança neste período" texto="Vagas, prioridade, tempos, PIX e avisos que o admin mudar aparecem aqui." />}
        aoMudarPagina={setPagina}
      >
        {(itens) => (
          <>
            <div className={cn(CARTAO, 'hidden p-0 md:block')}>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-32 pl-4">Quando</TableHead>
                    <TableHead>O que mudou</TableHead>
                    <TableHead>Antes e depois</TableHead>
                    <TableHead className="pr-4">Quem</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {itens.map((m) => (
                    <TableRow key={m.id}>
                      <TableCell className="numeros pl-4 align-top">{diaEHora(m.em)}</TableCell>
                      <TableCell className="align-top font-semibold whitespace-normal">{nomeDaMudanca(m)}</TableCell>
                      <TableCell className="align-top whitespace-normal">
                        <DeParaValores m={m} />
                      </TableCell>
                      <TableCell className="pr-4 align-top whitespace-normal">
                        <Quem usuario={m.usuario} motivo={m.motivo} />
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
            <ul className="space-y-3 md:hidden">
              {itens.map((m) => (
                <li key={m.id} className={cn(CARTAO, 'space-y-1')}>
                  <p className="font-semibold">{nomeDaMudanca(m)}</p>
                  <p className="break-words">
                    <DeParaValores m={m} />
                  </p>
                  <p className="text-sm text-muted-foreground">
                    <span className="numeros">{diaEHora(m.em)}</span> · <Quem usuario={m.usuario} motivo={null} />
                  </p>
                  {!m.usuario && m.motivo && <p className="text-sm text-muted-foreground">{m.motivo}</p>}
                </li>
              ))}
            </ul>
          </>
        )}
      </ListaPaginada>
    </section>
  )
}

// --- Avisos do WhatsApp -----------------------------------------------------------------------

const STATUS_DOS_AVISOS: StatusDoAviso[] = ['falhou', 'ignorada', 'registrada', 'pendente', 'enviada', 'entregue', 'lida']
const TIPOS_DE_AVISO: TipoDeAviso[] = ['iniciou', 'concluiu', 'entrega']

function SeloDoAviso({ status }: { status: StatusDoAviso }) {
  const variante =
    status === 'falhou'
      ? 'destructive'
      : status === 'registrada'
        ? 'alerta'
        : status === 'entregue' || status === 'lida'
          ? 'sucesso'
          : 'secondary'
  return <Badge variant={variante}>{TEXTO_DO_STATUS_DO_AVISO[status]}</Badge>
}

function AvisosDoWhatsApp() {
  const id = useId()
  const escolha = usePeriodo('7')
  const [filtro, setFiltro] = useState<FiltroDeAvisos>({ status: null, tipo: null })
  const [pagina, setPagina] = useState(1)
  const lista = useAvisos(escolha.periodo, filtro, pagina)
  const chave = JSON.stringify([escolha.periodo, filtro])
  const [ultima, setUltima] = useState(chave)
  if (ultima !== chave) {
    setUltima(chave)
    setPagina(1)
  }
  return (
    <section aria-labelledby="titulo-historico-avisos" className="space-y-4">
      <h3 id="titulo-historico-avisos" className="sr-only">
        Avisos do WhatsApp
      </h3>
      <SeletorDePeriodo {...escolha} />
      <div className="grid gap-3 sm:grid-cols-2 lg:max-w-2xl">
        <Escolha
          id={`${id}-status`}
          rotulo="Status do aviso"
          todos="Todos os status"
          valor={filtro.status ?? TODOS}
          aoMudar={(v) => setFiltro({ ...filtro, status: v === TODOS ? null : (v as StatusDoAviso) })}
          opcoes={STATUS_DOS_AVISOS.map((s) => ({ valor: s, nome: TEXTO_DO_STATUS_DO_AVISO[s] }))}
        />
        <Escolha
          id={`${id}-tipo`}
          rotulo="Aviso"
          todos="Todos os avisos"
          valor={filtro.tipo ?? TODOS}
          aoMudar={(v) => setFiltro({ ...filtro, tipo: v === TODOS ? null : (v as TipoDeAviso) })}
          opcoes={TIPOS_DE_AVISO.map((t) => ({ valor: t, nome: NOME_DO_AVISO[t] }))}
        />
      </div>
      <ListaPaginada
        consulta={lista}
        semPeriodo={!escolha.periodo}
        contagem={(n) => (n === 1 ? '1 aviso' : `${n} avisos`)}
        rotuloCarregando="Carregando os avisos…"
        erro="Não deu para carregar os avisos."
        vazio={
          <Vazio
            titulo="Nenhum aviso encontrado"
            texto={
              filtro.status || filtro.tipo
                ? 'Nenhum aviso passa nesses filtros no período.'
                : 'Os avisos aparecem quando uma lavagem começa, termina ou é entregue (os que estiverem ligados nas Configurações).'
            }
          />
        }
        aoMudarPagina={setPagina}
      >
        {(itens) => (
          <>
            <div className={cn(CARTAO, 'hidden p-0 md:block')}>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-32 pl-4">Quando</TableHead>
                    <TableHead>Cliente</TableHead>
                    <TableHead>Aviso</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead className="pr-4">Motivo</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {itens.map((n) => (
                    <TableRow key={n.id}>
                      <TableCell className="numeros pl-4 align-top">{diaEHora(n.criado_em)}</TableCell>
                      <TableCell className="align-top whitespace-normal">
                        <span className="font-semibold">{n.nome_cliente}</span>
                        <span className="numeros block text-muted-foreground">{n.placa}</span>
                      </TableCell>
                      <TableCell className="align-top">{NOME_DO_AVISO[n.tipo]}</TableCell>
                      <TableCell className="align-top">
                        <SeloDoAviso status={n.status} />
                      </TableCell>
                      <TableCell className="pr-4 align-top whitespace-normal text-muted-foreground">
                        {n.erro ?? '—'}
                        {n.tentativas > 1 && <span className="block text-sm">{n.tentativas} tentativas</span>}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
            <ul className="space-y-3 md:hidden">
              {itens.map((n) => (
                <li key={n.id} className={cn(CARTAO, 'space-y-1')}>
                  <div className="flex items-start justify-between gap-3">
                    <p className="font-semibold">{NOME_DO_AVISO[n.tipo]}</p>
                    <SeloDoAviso status={n.status} />
                  </div>
                  <p>
                    {n.nome_cliente} · <span className="numeros font-semibold">{n.placa}</span>
                  </p>
                  {n.erro && <p className="text-sm text-muted-foreground">{n.erro}</p>}
                  <p className="numeros text-sm text-muted-foreground">{diaEHora(n.criado_em)}</p>
                </li>
              ))}
            </ul>
          </>
        )}
      </ListaPaginada>
    </section>
  )
}

// --- Lista paginada com os estados --------------------------------------------------------------

function ListaPaginada<T>({
  consulta,
  semPeriodo,
  contagem,
  rotuloCarregando,
  erro,
  vazio,
  aoMudarPagina,
  children,
}: {
  consulta: UseQueryResult<Pagina<T>>
  semPeriodo: boolean
  contagem: (n: number) => string
  rotuloCarregando: string
  erro: string
  vazio: ReactNode
  aoMudarPagina: (pagina: number) => void
  children: (itens: T[]) => ReactNode
}) {
  const dados = consulta.data
  const antigos = consulta.isPlaceholderData
  let conteudo: ReactNode = null
  if (consulta.isPending) {
    conteudo = semPeriodo ? null : (
      <Carregando rotulo={rotuloCarregando}>
        <Esqueleto className="h-14" />
        <Esqueleto className="h-14" />
        <Esqueleto className="h-14" />
      </Carregando>
    )
  } else if (consulta.isError) {
    conteudo = (
      <ErroAoCarregar
        mensagem={`${erro} ${mensagemAmigavel(consulta.error)}`}
        aoTentarDeNovo={() => void consulta.refetch()}
        tentando={consulta.isFetching}
      />
    )
  } else if (dados && dados.total === 0) {
    conteudo = vazio
  } else if (dados) {
    conteudo = (
      <div className={cn('space-y-3 transition-opacity', antigos && 'opacity-60')}>
        {children(dados.itens)}
        <Paginacao pagina={dados.pagina} paginas={totalDePaginas(dados.total)} aoMudar={aoMudarPagina} />
      </div>
    )
  }
  return (
    <>
      <p role="status" className="min-h-5 text-sm">
        {dados && !consulta.isError && (
          <>
            <span className="font-semibold">{contagem(dados.total)}</span>
            {antigos && consulta.isFetching && <span className="text-muted-foreground"> · Atualizando…</span>}
          </>
        )}
      </p>
      {conteudo}
    </>
  )
}

// --- A aba ------------------------------------------------------------------------------------

const SECOES = [
  { valor: 'atendimentos', nome: 'Atendimentos' },
  { valor: 'configuracoes', nome: 'Configurações' },
  { valor: 'whatsapp', nome: 'Avisos do WhatsApp' },
] as const

export function AbaHistorico() {
  return (
    <section aria-labelledby="titulo-historico" className="space-y-4">
      <div className="space-y-1">
        <h2 id="titulo-historico" className="text-xl font-bold tracking-tight">
          Histórico
        </h2>
        <p className="text-muted-foreground">O que já aconteceu: atendimentos, mudanças de configuração e avisos enviados.</p>
      </div>
      <Tabs defaultValue="atendimentos">
        {/* No celular, três colunas iguais com o texto quebrando: nenhuma aba some para a direita. */}
        <TabsList variant="line" aria-label="Seções do histórico" className="grid w-full grid-cols-3 sm:flex sm:justify-start">
          {SECOES.map((s) => (
            <TabsTrigger
              key={s.valor}
              value={s.valor}
              className="min-w-0 px-1.5 text-center text-[0.8125rem] leading-tight whitespace-normal sm:flex-none sm:px-3 sm:text-sm sm:whitespace-nowrap"
            >
              {s.nome}
            </TabsTrigger>
          ))}
        </TabsList>
        <TabsContent value="atendimentos" className="mt-4">
          <AtendimentosPassados />
        </TabsContent>
        <TabsContent value="configuracoes" className="mt-4">
          <MudancasDeConfiguracao />
        </TabsContent>
        <TabsContent value="whatsapp" className="mt-4">
          <AvisosDoWhatsApp />
        </TabsContent>
      </Tabs>
    </section>
  )
}
