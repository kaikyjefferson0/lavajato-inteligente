import { Link } from 'react-router'
import { PaginaEmConstrucao } from '@/components/layout/PaginaEmConstrucao'
import { Button } from '@/components/ui/button'

export function Cliente() {
  return (
    <PaginaEmConstrucao
      titulo="Minha lavagem"
      acaoPrincipal="agendar (sem pedido) ou acompanhar (com pedido)"
      chegaNoPr="agendamento e check-in"
    >
      <p>Etapas, posição na fila, horário previsto, chat do bot, remarcar e cancelar.</p>
    </PaginaEmConstrucao>
  )
}

export function Operador() {
  return (
    <PaginaEmConstrucao
      titulo="Operação"
      acaoPrincipal="Iniciar próximo"
      chegaNoPr="agendamento e check-in"
    >
      <p>Abas Agenda do dia, Fila, Em lavagem e Prontos, e “+ Cliente no balcão”.</p>
    </PaginaEmConstrucao>
  )
}

export function Admin() {
  return (
    <PaginaEmConstrucao
      titulo="Painel do dono"
      acaoPrincipal="depende da aba"
      chegaNoPr="painel do admin"
    >
      <p>Abas Ao vivo, Histórico de mudanças, Finanças e Configurações e equipe.</p>
    </PaginaEmConstrucao>
  )
}

export function NaoEncontrada() {
  return (
    <section aria-labelledby="titulo-pagina" className="mx-auto max-w-conteudo space-y-4">
      <h1 id="titulo-pagina" className="text-2xl font-bold tracking-tight">
        Página não encontrada
      </h1>
      <p className="text-muted-foreground">O endereço não existe ou mudou.</p>
      <Button asChild>
        <Link to="/">Voltar ao início</Link>
      </Button>
    </section>
  )
}
