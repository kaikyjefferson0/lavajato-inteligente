import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ItensComPonto } from './ItensComPonto'

function separadores(container: HTMLElement) {
  return container.querySelectorAll('[data-separador]')
}

describe('ItensComPonto', () => {
  it('põe um "·" entre os itens, nunca antes do primeiro', () => {
    const { container } = render(<ItensComPonto itens={['Gol', 'ABC1D23', 'Lavagem simples']} />)
    expect(container).toHaveTextContent('Gol · ABC1D23 · Lavagem simples')
    expect(container.textContent?.trimStart().startsWith('Gol')).toBe(true)
    expect(separadores(container)).toHaveLength(2)
  })

  it('cada "·" abre o item seguinte, para ser cortado quando esse item começa uma linha', () => {
    const { container } = render(<ItensComPonto itens={['Gol', 'ABC1D23']} />)
    const ponto = separadores(container)[0]!
    // O ponto e o texto do item ficam juntos no mesmo bloco, com o ponto primeiro.
    expect(ponto.parentElement).toHaveTextContent('· ABC1D23')
    expect(ponto.nextElementSibling).toHaveTextContent('ABC1D23')
    // A lista é puxada para a esquerda pela largura do ponto e a caixa corta o que sobra.
    const caixa = container.firstElementChild as HTMLElement
    expect(caixa).toHaveClass('overflow-hidden')
    expect(caixa.firstElementChild).toHaveClass('-ml-5', 'flex-wrap')
    expect(ponto).toHaveClass('w-5')
  })

  it('ignora itens vazios', () => {
    const { container } = render(<ItensComPonto itens={['Fila', null, false, '', undefined, 'chegou às 09:00']} />)
    expect(container).toHaveTextContent('Fila · chegou às 09:00')
    expect(separadores(container)).toHaveLength(1)
  })
})
