import { Fragment, type ReactNode } from 'react'
import { cn } from '@/lib/utils'

/**
 * Itens separados por "·" que nunca deixam o ponto sozinho no começo nem no fim da linha.
 *
 * Cada item (menos o primeiro) traz o "·" antes dele, numa faixa de largura fixa. A lista
 * interna é puxada para a esquerda pela mesma largura e o contêiner corta o que sai dele: quando
 * a linha quebra, o "·" do item que abre a linha nova fica fora da área visível. O primeiro item
 * ganha a margem no lugar do ponto. Cada item continua inteiro e pode quebrar por dentro se for
 * maior que a linha.
 */
export function ItensComPonto({ itens, className }: { itens: ReactNode[]; className?: string }) {
  const visiveis = itens.filter((item) => item !== null && item !== undefined && item !== false && item !== '')
  return (
    <span className={cn('block overflow-hidden', className)}>
      <span className="-ml-5 flex flex-wrap">
        {/* Os espaços em volta do ponto somem no flex, mas separam as palavras para o leitor de tela. */}
        {visiveis.map((item, i) => (
          <Fragment key={i}>
            {i > 0 && ' '}
            <span className={cn('flex min-w-0', i === 0 && 'ml-5')}>
              {i > 0 && (
                <>
                  <span data-separador="" className="w-5 shrink-0 text-center">
                    ·
                  </span>{' '}
                </>
              )}
              <span className="min-w-0">{item}</span>
            </span>
          </Fragment>
        ))}
      </span>
    </span>
  )
}
