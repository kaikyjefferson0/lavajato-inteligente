import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { renderizarEm, usuarioFalso } from '@/test/renderizar'
import { fixarRelogio, servidorFalso } from '@/test/servidorFalso'

beforeEach(() => fixarRelogio())
afterEach(() => vi.useRealTimers())

const CONSENTIMENTO = 'Quero receber avisos da minha lavagem pelo WhatsApp'

describe('Meu perfil', () => {
  it('abre pelo item "Meu perfil" do menu do usuário, com os dados da conta', async () => {
    servidorFalso({ usuario: usuarioFalso('cliente', { whatsapp_consentimento: false }) })
    const usuario = userEvent.setup()
    const { router } = renderizarEm('/cliente')

    await usuario.click(await screen.findByRole('button', { name: 'Ana Lima Cliente' }))
    await usuario.click(await screen.findByRole('menuitem', { name: 'Meu perfil' }))

    expect(await screen.findByRole('heading', { name: 'Meu perfil' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/perfil')
    expect(screen.getByLabelText('Nome')).toHaveValue('Ana Lima')
    expect(screen.getByLabelText('Celular')).toHaveValue('(81) 99999-9999')
    expect(screen.getByRole('checkbox', { name: CONSENTIMENTO })).not.toBeChecked()
    expect(screen.getByText('ana@exemplo.com')).toBeInTheDocument()
  })

  it('salva o consentimento, avisa com toast e o agendamento passa a mostrar que a pessoa já recebe', async () => {
    const { enviados, estado } = servidorFalso({ usuario: usuarioFalso('cliente', { whatsapp_consentimento: false }) })
    const usuario = userEvent.setup()
    const { router } = renderizarEm('/perfil')

    await usuario.click(await screen.findByRole('checkbox', { name: CONSENTIMENTO }))
    await usuario.click(screen.getByRole('button', { name: 'Salvar' }))

    expect(await screen.findByText('Perfil salvo')).toBeInTheDocument()
    expect(enviados('PATCH', '/usuarios/eu')).toEqual([
      { nome: 'Ana Lima', celular: '81999999999', whatsapp_consentimento: true },
    ])
    expect(estado.usuario.whatsapp_consentimento).toBe(true)

    await router.navigate('/cliente')
    const caixa = await screen.findByRole('checkbox', { name: 'Me avise no WhatsApp quando meu carro ficar pronto' })
    expect(caixa).toBeChecked()
    expect(caixa).toHaveAccessibleDescription(/Você já recebe avisos pelo WhatsApp/)
  })

  it('retira o consentimento quando a pessoa desmarca', async () => {
    const { enviados } = servidorFalso({ usuario: usuarioFalso('cliente', { whatsapp_consentimento: true }) })
    const usuario = userEvent.setup()
    renderizarEm('/perfil')

    const caixa = await screen.findByRole('checkbox', { name: CONSENTIMENTO })
    expect(caixa).toBeChecked()
    await usuario.click(caixa)
    await usuario.click(screen.getByRole('button', { name: 'Salvar' }))

    expect(await screen.findByText('Perfil salvo')).toBeInTheDocument()
    expect(enviados('PATCH', '/usuarios/eu')[0]).toMatchObject({ whatsapp_consentimento: false })
  })

  it('edita nome e celular com a máscara do cadastro e valida antes de enviar', async () => {
    const { enviados } = servidorFalso()
    const usuario = userEvent.setup()
    renderizarEm('/perfil')

    const celular = await screen.findByLabelText('Celular')
    await usuario.clear(celular)
    await usuario.type(celular, '8198')
    await usuario.click(screen.getByRole('button', { name: 'Salvar' }))

    expect(celular).toHaveValue('(81) 98')
    expect(celular).toHaveFocus()
    expect(celular).toHaveAccessibleDescription(/Informe um celular válido com DDD/)
    expect(enviados('PATCH', '/usuarios/eu')).toEqual([])

    await usuario.type(celular, '7776666')
    await usuario.clear(screen.getByLabelText('Nome'))
    await usuario.type(screen.getByLabelText('Nome'), 'Ana Maria Lima')
    await usuario.click(screen.getByRole('button', { name: 'Salvar' }))

    expect(await screen.findByText('Perfil salvo')).toBeInTheDocument()
    expect(enviados('PATCH', '/usuarios/eu')).toEqual([
      { nome: 'Ana Maria Lima', celular: '81987776666', whatsapp_consentimento: false },
    ])
    // O cabeçalho já mostra o nome novo (a resposta da API vira o usuário atual).
    expect(within(screen.getByRole('banner')).getByRole('button', { name: 'Ana Maria Lima Cliente' })).toBeInTheDocument()
  })

  it('é só do cliente: o operador vai para a tela dele', async () => {
    servidorFalso({ usuario: usuarioFalso('operador') })
    const { router } = renderizarEm('/perfil')

    expect(await screen.findByRole('heading', { name: 'Operação' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/operador')
  })
})
