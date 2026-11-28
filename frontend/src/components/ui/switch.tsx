import * as React from "react"
import { cn } from "cn"
import { Switch as SwitchPrimitive } from "radix-ui"

/**
 * Switch do shadcn/ui (radix-nova), ajustado ao projeto (seção 15):
 * - 48×28 px visíveis e área de toque de 48×44 (`after:-inset-y-2`), o mínimo de 44 px;
 * - sem `outline-none`: o anel de foco é o global de `:focus-visible` (2 px na cor `--ring`);
 * - desligado com `bg-input` (borda de campo, 3:1) e ligado com `bg-primary`;
 * - desabilitado só esmaece: quem usa diz o motivo em texto ao lado (`aria-describedby`).
 * `role="switch"` e `aria-checked` vêm do Radix.
 */
function Switch({ className, ...props }: React.ComponentProps<typeof SwitchPrimitive.Root>) {
  return (
    <SwitchPrimitive.Root
      data-slot="switch"
      className={cn(
        "peer group/switch relative inline-flex h-7 w-12 shrink-0 cursor-pointer items-center rounded-full border-2 border-transparent transition-colors after:absolute after:inset-x-0 after:-inset-y-2 aria-invalid:border-destructive data-[state=checked]:bg-primary data-[state=unchecked]:bg-input data-disabled:cursor-not-allowed data-disabled:opacity-50",
        className
      )}
      {...props}
    >
      <SwitchPrimitive.Thumb
        data-slot="switch-thumb"
        className="pointer-events-none block size-6 rounded-full bg-background shadow-sm ring-0 transition-transform data-[state=checked]:translate-x-5 data-[state=unchecked]:translate-x-0"
      />
    </SwitchPrimitive.Root>
  )
}

export { Switch }
