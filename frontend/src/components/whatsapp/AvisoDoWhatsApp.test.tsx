import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import type { AvisoWhatsApp, ModoDoWhatsApp, StatusDoAviso } from '@/lib/agenda'
import { atendimentoFalso } from '@/test/servidorFalso'
import { AvisoDoWhatsApp } from './AvisoDoWhatsApp'

const TEXTO = 'Olá, Ana! Começamos a lavagem do seu Onix (ABC1D23).\nAcompanhe: http://localhost:5173/acompanhar/abc'

function aviso(status: StatusDoAviso | null, extra: Partial<AvisoWhatsApp> = {}): AvisoWhatsApp {
  return { tipo: 'iniciou', status, erro: null, motivo: null, texto: TEXTO, ...extra }
}

const COM_CONSENTIMENTO = { celular: '+5581900000042', whatsapp_consentimento: true }

function desenhar(
  a: AvisoWhatsApp | null,
  modo: ModoDoWhatsApp = 'cloud_api',
  cliente: { celular: string | null; whatsapp_consentimento: boolean } = COM_CONSENTIMENTO,
) {
  return render(
    <>
      <p id="carro">ABC1D23, Ana</p>
      <AvisoDoWhatsApp atendimento={atendimentoFalso(cliente)} aviso={a} modo={modo} descritor="carro" />
    </>,
  )
}

const botao = () => screen.queryByRole('link', { name: /Enviar pelo WhatsApp/ })

describe('status do aviso por WhatsApp no card do operador', () => {
  it.each([
    ['pendente', 'Enviando aviso…'],
    ['enviada', 'Aviso enviado'],
    ['entregue', 'Aviso entregue'],
    ['lida', 'Aviso lido'],
  ] as const)('%s: ícone e texto acessível, sem o botão de reserva', (status, texto) => {
    const { container } = desenhar(aviso(status))

    expect(screen.getByText(texto)).toBeInTheDocument()
    expect(screen.getByText('WhatsApp de início:')).toHaveClass('sr-only')
    expect(container.querySelector('svg[aria-hidden="true"]')).not.toBeNull()
    expect(botao()).not.toBeInTheDocument()
  })

  it('falhou: motivo visível, no tooltip pelo teclado, e o botão wa.me com o texto e o link', async () => {
    desenhar(aviso('falhou', { erro: 'Conta do WhatsApp Business bloqueada: verifique a empresa na Meta', motivo: '131031' }))

    expect(screen.getByText('Aviso não enviado')).toBeInTheDocument()
    expect(screen.getByText(/Conta do WhatsApp Business bloqueada/)).toBeInTheDocument()
    await userEvent.tab()
    expect(await screen.findByRole('tooltip')).toHaveTextContent('verifique a empresa na Meta')

    const link = botao()
    expect(link).toHaveAttribute(
      'href',
      `https://wa.me/5581900000042?text=${encodeURIComponent(TEXTO)}`,
    )
    expect(decodeURIComponent(link!.getAttribute('href')!)).toContain('/acompanhar/abc')
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
    expect(link).toHaveAccessibleDescription('ABC1D23, Ana')
  })

  it('modo console: "Modo teste: envie pelo botão" e o botão aparece sempre', () => {
    desenhar(aviso('registrada'), 'console')

    expect(screen.getByText('Modo teste: envie pelo botão')).toBeInTheDocument()
    expect(screen.queryByText(/Aviso enviado|entregue|lido/)).not.toBeInTheDocument()
    expect(botao()).toBeInTheDocument()
  })

  it('modo console com o aviso desligado pelo admin: ainda dá para enviar pelo botão', () => {
    desenhar(aviso(null), 'console')

    expect(botao()).toBeInTheDocument()
  })

  it('cloud_api: o botão só aparece quando falhou ou foi ignorado', () => {
    const { rerender } = desenhar(aviso('enviada'))
    expect(botao()).not.toBeInTheDocument()

    rerender(
      <AvisoDoWhatsApp
        atendimento={atendimentoFalso(COM_CONSENTIMENTO)}
        aviso={aviso('ignorada', { erro: 'A ação foi desfeita antes do envio', motivo: 'acao_desfeita' })}
        modo="cloud_api"
        descritor="carro"
      />,
    )
    expect(botao()).toBeInTheDocument()
  })
})

describe('consentimento: o wa.me nunca aparece sem autorização do cliente', () => {
  const SEM_CONSENTIMENTO = { celular: '+5581900000042', whatsapp_consentimento: false }
  const IGNORADA = aviso('ignorada', {
    erro: 'O cliente não autorizou avisos pelo WhatsApp',
    motivo: 'sem_consentimento',
  })

  it.each(['console', 'cloud_api'] as const)('%s: ignorada por falta de consentimento, sem botão', (modo) => {
    desenhar(IGNORADA, modo, SEM_CONSENTIMENTO)

    expect(screen.getByText('O cliente não autorizou avisos pelo WhatsApp')).toBeInTheDocument()
    expect(botao()).not.toBeInTheDocument()
  })

  it('modo console sem consentimento: nem status nem botão', () => {
    const { container } = desenhar(aviso(null), 'console', SEM_CONSENTIMENTO)

    expect(container.querySelector('a')).toBeNull()
  })

  it('com consentimento mas sem celular (balcão): sem botão', () => {
    desenhar(aviso('falhou', { erro: 'Erro' }), 'cloud_api', { celular: null, whatsapp_consentimento: true })

    expect(botao()).not.toBeInTheDocument()
  })

  it('sem texto da mensagem (nada para enviar): sem botão', () => {
    desenhar(aviso('falhou', { erro: 'Erro', texto: null }))

    expect(botao()).not.toBeInTheDocument()
  })
})
