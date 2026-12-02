import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { renderizarEm, usuarioFalso } from '@/test/renderizar'
import { servidorFalso } from '@/test/servidorFalso'

const admin = usuarioFalso('admin', { id: 7, nome: 'Dona' })

async function abrir() {
  renderizarEm('/admin')
  return screen.findByRole('region', { name: 'Avisos por WhatsApp' })
}

describe('/admin: Configurações > Avisos por WhatsApp', () => {
  it('três interruptores: início e conclusão ligados, entrega desligada por padrão', async () => {
    servidorFalso({ usuario: admin })
    const cartao = await abrir()

    expect(within(cartao).getByRole('switch', { name: 'Início da lavagem' })).toHaveAttribute('aria-checked', 'true')
    expect(within(cartao).getByRole('switch', { name: 'Lavagem concluída' })).toHaveAttribute('aria-checked', 'true')
    expect(within(cartao).getByRole('switch', { name: 'Agradecimento na entrega' })).toHaveAttribute(
      'aria-checked',
      'false',
    )
  })

  it('modo console: o indicador diz modo teste com ícone e texto', async () => {
    servidorFalso({ usuario: admin })
    const cartao = await abrir()

    expect(within(cartao).getByText('WhatsApp: modo teste (console).')).toBeInTheDocument()
    expect(within(cartao).queryByText('WhatsApp: conectado.')).not.toBeInTheDocument()
  })

  it('modo Cloud API: o indicador diz conectado', async () => {
    servidorFalso({ usuario: admin, config: { whatsapp_modo: 'cloud_api' } })
    const cartao = await abrir()

    expect(within(cartao).getByText('WhatsApp: conectado.')).toBeInTheDocument()
  })

  it('ligar a entrega salva na hora só os avisos', async () => {
    const { enviados } = servidorFalso({ usuario: admin })
    const cartao = await abrir()

    await userEvent.click(within(cartao).getByRole('switch', { name: 'Agradecimento na entrega' }))

    expect(await screen.findByText('Aviso "Agradecimento na entrega" ligado')).toBeInTheDocument()
    await waitFor(() =>
      expect(enviados('PATCH', '/configuracoes')).toEqual([{ whatsapp_avisos: ['iniciou', 'concluiu', 'entrega'] }]),
    )
    expect(within(cartao).getByRole('switch', { name: 'Agradecimento na entrega' })).toHaveAttribute(
      'aria-checked',
      'true',
    )
  })
})
