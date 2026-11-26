import { LoaderCircle } from 'lucide-react'
import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router'
import { Button } from '@/components/ui/button'
import { mensagemDeErro } from '@/lib/api'
import {
  DESTINO_POR_PAPEL,
  podeAcessar,
  ROTA_TROCAR_SENHA,
  useUsuarioAtual,
  type Papel,
} from '@/lib/auth'

type Props = {
  papeis: readonly Papel[]
  children: ReactNode
  /** Só a tela de troca de senha: abre mesmo com a troca pendente (as outras mandam para ela). */
  telaDaTrocaDeSenha?: boolean
}

/**
 * Só UX: a barreira real é a API (401/403).
 * Sem sessão → /login. Senha provisória → /trocar-senha. Papel errado → a tela do próprio
 * papel. O administrador entra nas de operador.
 */
export function RotaProtegida({ papeis, children, telaDaTrocaDeSenha = false }: Props) {
  const usuario = useUsuarioAtual()
  const local = useLocation()

  if (usuario.isPending) {
    return (
      <p role="status" className="flex items-center gap-2 text-muted-foreground">
        <LoaderCircle aria-hidden="true" className="size-5 motion-safe:animate-spin" />
        Carregando…
      </p>
    )
  }

  if (usuario.isError) {
    return (
      <div className="mx-auto max-w-conteudo space-y-3">
        <p role="alert" className="rounded-lg bg-destructive-soft p-3 text-destructive">
          {mensagemDeErro(usuario.error)}
        </p>
        <Button variant="outline" onClick={() => void usuario.refetch()}>
          Tentar de novo
        </Button>
      </div>
    )
  }

  if (usuario.data === null) {
    return <Navigate to="/login" replace state={{ de: local.pathname }} />
  }

  if (usuario.data.deve_trocar_senha && !telaDaTrocaDeSenha) {
    return <Navigate to={ROTA_TROCAR_SENHA} replace />
  }

  if (!podeAcessar(usuario.data.papel, papeis)) {
    return <Navigate to={DESTINO_POR_PAPEL[usuario.data.papel]} replace />
  }

  return children
}
