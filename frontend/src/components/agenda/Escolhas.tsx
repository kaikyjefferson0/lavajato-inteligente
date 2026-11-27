import { Clock } from 'lucide-react'
import { Carregando, ErroAoCarregar, Esqueleto } from '@/components/estado/Estados'
import { GrupoDeOpcoes } from '@/components/agenda/GrupoDeOpcoes'
import { Badge } from '@/components/ui/badge'
import {
  formatarDuracao,
  formatarPreco,
  mensagemAmigavel,
  NOME_DO_STATUS,
  rotuloDoDia,
  useGrade,
  vagasLivres,
  type Servico,
  type StatusAtendimento,
} from '@/lib/agenda'
import { cn } from '@/lib/utils'

/** Selo de status. O texto diz o status; a cor só reforça. */
const VARIANTE: Record<StatusAtendimento, 'info' | 'sucesso' | 'alerta' | 'secondary' | 'destructive'> = {
  agendado: 'info',
  aguardando: 'alerta',
  em_lavagem: 'info',
  concluido: 'sucesso',
  entregue: 'secondary',
  cancelado: 'secondary',
  nao_compareceu: 'destructive',
}

export function SeloDeStatus({ status }: { status: StatusAtendimento }) {
  return <Badge variant={VARIANTE[status]}>{NOME_DO_STATUS[status]}</Badge>
}

/** Passo 1: tipo de lavagem em cartões grandes (nome, preço e tempo). */
export function CartoesDeServico({
  id,
  servicos,
  valor,
  aoMudar,
  erro,
  compacto = false,
  mostrarPreco = true,
}: {
  id: string
  servicos: Servico[]
  valor: number | null
  aoMudar: (id: number) => void
  erro?: string | null
  /** No Dialog do balcão: uma coluna, sem a descrição. */
  compacto?: boolean
  /** D16: o operador só vê o valor na entrega. */
  mostrarPreco?: boolean
}) {
  return (
    <GrupoDeOpcoes
      id={id}
      nome={`${id}-servico`}
      legenda="Tipo de lavagem"
      valor={valor === null ? null : String(valor)}
      aoMudar={(v) => aoMudar(Number(v))}
      erro={erro}
      className={compacto ? 'grid-cols-1' : 'grid-cols-1 sm:grid-cols-3'}
      classeDaOpcao={compacto ? 'py-2.5' : 'p-4'}
      opcoes={servicos.map((s) => ({
        valor: String(s.id),
        conteudo: (
          <span className={cn('flex w-full gap-1', compacto ? 'items-center justify-between gap-3 pr-5' : 'h-full flex-col')}>
            <span className={cn('font-semibold', !compacto && 'text-lg')}>{s.nome}</span>{' '}
            {!compacto && s.descricao && (
              <span className="text-sm text-muted-foreground">{s.descricao}</span>
            )}{' '}
            <span className={cn('flex items-baseline gap-3 whitespace-nowrap', !compacto && 'mt-auto pt-2')}>
              {mostrarPreco && (
                <span className={cn('numeros font-bold', !compacto && 'text-xl')}>
                  {formatarPreco(s.preco_centavos)}
                </span>
              )}{' '}
              {formatarDuracao(s.duracao_min) && (
                <span className="inline-flex items-center gap-1 text-sm text-muted-foreground">
                  <Clock aria-hidden="true" className="size-4" />
                  <span className="sr-only">cerca de</span>
                  {formatarDuracao(s.duracao_min)}
                </span>
              )}
            </span>
          </span>
        ),
      }))}
    />
  )
}

/** Passo 2: data em botões dos próximos dias abertos ("Hoje", "Amanhã", "sex 28/11"). */
export function EscolhaDeData({
  id,
  dias,
  hoje,
  valor,
  aoMudar,
  erro,
}: {
  id: string
  dias: string[]
  hoje: string
  valor: string | null
  aoMudar: (dia: string) => void
  erro?: string | null
}) {
  return (
    <GrupoDeOpcoes
      id={id}
      nome={`${id}-data`}
      legenda="Dia"
      valor={valor}
      aoMudar={aoMudar}
      erro={erro}
      className="grid-cols-3 sm:grid-cols-7"
      classeDaOpcao="items-center justify-center px-2 text-center font-semibold whitespace-nowrap"
      opcoes={dias.map((dia) => ({ valor: dia, conteudo: rotuloDoDia(dia, hoje) }))}
    />
  )
}

/** Passo 3: horários do dia com as vagas livres; os lotados ficam desabilitados com "Lotado". */
export function EscolhaDeHorario({
  id,
  data,
  valor,
  aoMudar,
  erro,
  atual,
}: {
  id: string
  data: string | null
  valor: string | null
  aoMudar: (horario: string) => void
  erro?: string | null
  /** No remarcar: o horário que a pessoa já tem, marcado como "Seu horário". */
  atual?: { data: string; horario: string | null }
}) {
  const grade = useGrade(data)

  if (data === null) return null
  if (grade.isPending) {
    return (
      <div className="space-y-2">
        <p className="text-base font-semibold">Horário</p>
        <Carregando rotulo="Carregando os horários…">
          <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
            {Array.from({ length: 6 }, (_, i) => (
              <Esqueleto key={i} className="h-16" />
            ))}
          </div>
        </Carregando>
      </div>
    )
  }
  if (grade.isError) {
    return (
      <ErroAoCarregar
        mensagem={`Não deu para carregar os horários. ${mensagemAmigavel(grade.error)}`}
        aoTentarDeNovo={() => void grade.refetch()}
        tentando={grade.isFetching}
      />
    )
  }
  if (grade.data.horarios.length === 0) {
    return (
      <div className="space-y-2">
        <p className="text-base font-semibold">Horário</p>
        <p className="rounded-xl border border-dashed bg-card p-4 text-muted-foreground">
          {grade.data.motivo?.mensagem ?? 'Não há horários neste dia'}. Escolha outro dia.
        </p>
      </div>
    )
  }
  const todosLotados = grade.data.horarios.every((h) => h.vagas_livres <= 0)
  return (
    <div className="space-y-2">
      <GrupoDeOpcoes
        id={id}
        nome={`${id}-horario`}
        legenda="Horário"
        valor={valor}
        aoMudar={aoMudar}
        erro={erro}
        className="grid-cols-3 sm:grid-cols-5 lg:grid-cols-6"
        classeDaOpcao="flex-col items-center justify-center py-2 text-center"
        opcoes={grade.data.horarios.map((h) => {
          const meu = atual?.data === data && atual.horario === h.horario
          return {
            valor: h.horario,
            // O próprio horário não é escolha de remarcação (seria a mesma coisa).
            desabilitada: meu || h.vagas_livres <= 0,
            conteudo: (
              <>
                <span className="numeros text-lg font-bold">{h.horario}</span>{' '}
                {/* O espaço acima separa as duas partes no nome acessível ("10:00 2 vagas"). */}
                <span className="text-sm">{meu ? 'Seu horário' : vagasLivres(h.vagas_livres)}</span>
              </>
            ),
          }
        })}
      />
      {todosLotados && (
        <p className="text-muted-foreground">Todos os horários deste dia estão lotados. Escolha outro dia.</p>
      )}
    </div>
  )
}
