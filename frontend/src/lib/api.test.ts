import { describe, expect, it, vi } from 'vitest'
import { respostaJson } from '@/test/renderizar'
import { api, ErroApi, mensagemDeErro } from './api'
import { deveTentarDeNovo } from './query'

describe('cliente da API', () => {
  it('usa /api/v1 na mesma origem e manda o cookie', async () => {
    const fetchFalso = vi.fn().mockResolvedValue(respostaJson(200, { status: 'ok' }))
    vi.stubGlobal('fetch', fetchFalso)

    await expect(api.get('/health')).resolves.toEqual({ status: 'ok' })

    const [url, init] = fetchFalso.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('/api/v1/health')
    expect(init.credentials).toBe('include')
    expect(init.method).toBe('GET')
  })

  it('envia JSON no corpo das escritas', async () => {
    const fetchFalso = vi.fn().mockResolvedValue(respostaJson(201, { id: 1 }))
    vi.stubGlobal('fetch', fetchFalso)

    await api.post('/atendimentos', { placa: 'ABC1D23' })

    const init = fetchFalso.mock.calls[0]?.[1] as RequestInit
    expect(init.body).toBe('{"placa":"ABC1D23"}')
    expect((init.headers as Record<string, string>)['Content-Type']).toBe('application/json')
  })

  it('transforma o erro padrão em ErroApi', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        respostaJson(409, { erro: { codigo: 'horario_lotado', mensagem: 'Sem vagas' } }),
      ),
    )

    const erro = await api.get('/x').catch((e: unknown) => e)

    expect(erro).toBeInstanceOf(ErroApi)
    expect(erro).toMatchObject({ status: 409, codigo: 'horario_lotado', message: 'Sem vagas' })
  })

  it('erro sem o formato padrão vira mensagem genérica', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('<html>', { status: 502 })))

    const erro = await api.get('/x').catch((e: unknown) => e)

    expect(erro).toMatchObject({ status: 502, codigo: 'erro_inesperado' })
  })

  it('falha de rede vira sem_conexao', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))

    const erro = await api.get('/x').catch((e: unknown) => e)

    expect(erro).toMatchObject({ status: 0, codigo: 'sem_conexao' })
    expect(mensagemDeErro(erro)).toMatch(/Sem conexão/)
  })

  it('204 devolve undefined', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 204 })))

    await expect(api.delete('/sessoes/atual')).resolves.toBeUndefined()
  })

  it('não repete a consulta em erro 4xx', () => {
    expect(deveTentarDeNovo(0, new ErroApi(401, 'nao_autenticado', 'x'))).toBe(false)
    expect(deveTentarDeNovo(0, new ErroApi(503, 'indisponivel', 'x'))).toBe(true)
    expect(deveTentarDeNovo(2, new ErroApi(503, 'indisponivel', 'x'))).toBe(false)
  })
})
