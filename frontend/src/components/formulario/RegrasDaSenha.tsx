import { Check, Circle } from 'lucide-react'
import { regrasDaSenha } from '@/lib/validacao'

/**
 * Checklist ao vivo da regra de senha, usado como dica dos campos de senha nova.
 * Cada item diz em texto se foi atendido (", atendido" / ", pendente"), não só pela cor ou ícone.
 * Não é aria-live (anunciaria a cada tecla): o leitor de tela lê pelo aria-describedby do campo.
 */
export function RegrasDaSenha({ senha }: { senha: string }) {
  return (
    // Sem aria-label na lista: ele substituiria os itens na descrição do campo. O prefixo vai em texto.
    <ul className="space-y-0.5">
      <li className="sr-only">A senha precisa ter:</li>
      {regrasDaSenha(senha).map((regra) => (
        <li
          key={regra.texto}
          className={`flex items-center gap-1.5 ${regra.ok ? 'text-success' : 'text-muted-foreground'}`}
        >
          {regra.ok ? (
            <Check aria-hidden="true" className="size-4 shrink-0" strokeWidth={3} />
          ) : (
            <Circle aria-hidden="true" className="size-4 shrink-0" />
          )}
          {regra.texto}
          <span className="sr-only">{regra.ok ? ', atendido;' : ', pendente;'}</span>
        </li>
      ))}
    </ul>
  )
}
