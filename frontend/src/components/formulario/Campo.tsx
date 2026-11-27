import { CircleAlert, Eye, EyeOff } from 'lucide-react'
import { useState, type ComponentProps, type ReactNode, type Ref } from 'react'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

type Props = Omit<ComponentProps<'input'>, 'id'> & {
  id: string
  rotulo: string
  erro?: string | null
  /** Ajuda permanente (regra, exemplo). Continua visível quando há erro: o erro vem logo abaixo. */
  dica?: ReactNode
  /** Elemento dentro do campo, à direita (ex.: botão de mostrar a senha). */
  fim?: ReactNode
  /** Todos os campos das telas de acesso são obrigatórios; o leitor de tela anuncia. */
  obrigatorio?: boolean
  ref?: Ref<HTMLInputElement>
}

/**
 * Campo com rótulo visível, dica e erro logo abaixo, ligados por aria-describedby.
 * O erro entra numa região aria-live: o leitor de tela anuncia sem tirar o foco do campo.
 */
export function Campo({
  id,
  rotulo,
  erro,
  dica,
  fim,
  obrigatorio = true,
  className,
  ...props
}: Props) {
  const idDica = dica ? `${id}-dica` : undefined
  const idErro = `${id}-erro`
  const descritores = [idDica, erro ? idErro : undefined].filter(Boolean).join(' ') || undefined

  return (
    <div className="space-y-1.5">
      <Label htmlFor={id} className="text-base font-semibold">
        {rotulo}
      </Label>
      <div className="relative">
        <Input
          id={id}
          aria-required={obrigatorio || undefined}
          aria-invalid={erro ? true : undefined}
          aria-describedby={descritores}
          className={fim ? `pr-12 ${className ?? ''}` : className}
          {...props}
        />
        {fim && <div className="absolute inset-y-0 right-0 flex items-center">{fim}</div>}
      </div>
      {dica && (
        <div id={idDica} className="text-sm text-muted-foreground">
          {dica}
        </div>
      )}
      <p id={idErro} aria-live="polite" className="text-sm font-medium text-destructive empty:hidden">
        {erro && (
          <span className="flex items-start gap-1.5">
            <CircleAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
            {erro}
          </span>
        )}
      </p>
    </div>
  )
}

type PropsSenha = Omit<Props, 'type' | 'fim'> & {
  /** Nome do botão de mostrar; o padrão é "Mostrar " + rótulo em minúsculas. */
  rotuloMostrar?: string
}

/**
 * Campo de senha com botão de mostrar/ocultar (44×44). Colar e gerenciador de senha liberados.
 * O nome do botão inclui o rótulo ("Mostrar senha nova"): com três campos na mesma tela, o
 * leitor de tela sabe qual deles o botão revela.
 */
export function CampoSenha({ id, rotulo, rotuloMostrar, ...props }: PropsSenha) {
  const [visivel, setVisivel] = useState(false)
  return (
    <Campo
      id={id}
      rotulo={rotulo}
      type={visivel ? 'text' : 'password'}
      fim={
        <button
          type="button"
          onClick={() => setVisivel((v) => !v)}
          aria-label={rotuloMostrar ?? `Mostrar ${rotulo.toLowerCase()}`}
          aria-pressed={visivel}
          aria-controls={id}
          className="grid size-11 place-items-center rounded-lg text-muted-foreground hover:text-foreground"
        >
          {visivel ? (
            <EyeOff aria-hidden="true" className="size-5" />
          ) : (
            <Eye aria-hidden="true" className="size-5" />
          )}
        </button>
      }
      {...props}
    />
  )
}
