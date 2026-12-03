import { FlaskConical, LogIn } from 'lucide-react'
import { useNavigate } from 'react-router'
import { ErroDoEnvio } from '@/components/formulario/Envio'
import { Button } from '@/components/ui/button'
import { mensagemDeErro } from '@/lib/api'
import { destinoDoUsuario, useEntrar } from '@/lib/auth'
import { useDemonstracao, type ContaPublica } from '@/lib/demo'

const NOME_DO_PAPEL: Record<ContaPublica['papel'], string> = {
  admin: 'Administrador',
  operador: 'Operador',
  cliente: 'Cliente',
}

/**
 * Só com DEMO=true na API: diz que os dados são fictícios e mostra os três acessos públicos,
 * cada um com um botão que já entra na conta (a senha também aparece, para quem prefere digitar).
 */
export function AvisoDaDemo() {
  const demo = useDemonstracao()
  const entrar = useEntrar()
  const navegar = useNavigate()

  if (!demo.data?.ativo || !demo.data.senha) return null
  const senha = demo.data.senha

  function entrarComo(email: string) {
    if (entrar.isPending) return
    entrar.mutate(
      { email, senha },
      { onSuccess: (sessao) => void navegar(destinoDoUsuario(sessao.usuario), { replace: true }) },
    )
  }

  return (
    <section aria-labelledby="titulo-demo" className="mb-4 rounded-xl border border-primary/30 bg-accent p-4 text-accent-foreground">
      <h2 id="titulo-demo" className="flex items-center gap-2 font-semibold">
        <FlaskConical aria-hidden="true" className="size-5 shrink-0" />
        Ambiente de demonstração
      </h2>
      <p className="mt-1">Os dados são fictícios e reiniciam todo dia.</p>
      <ul className="mt-3 space-y-2">
        {demo.data.contas.map((conta) => (
          <li key={conta.email}>
            <Button
              type="button"
              variant="outline"
              className="h-auto min-h-11 w-full justify-start gap-3 bg-card py-2 text-left text-foreground"
              disabled={entrar.isPending}
              onClick={() => entrarComo(conta.email)}
            >
              <LogIn aria-hidden="true" className="size-4 shrink-0" />
              <span className="min-w-0">
                <span className="block font-semibold">Entrar como {NOME_DO_PAPEL[conta.papel]}</span>
                <span className="block font-normal break-all text-muted-foreground">{conta.email}</span>
              </span>
            </Button>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-sm">
        Senha das três contas: <span className="font-mono font-semibold break-all">{senha}</span>
      </p>
      {entrar.isError && (
        <div className="mt-3">
          <ErroDoEnvio mensagem={mensagemDeErro(entrar.error)} />
        </div>
      )}
    </section>
  )
}
