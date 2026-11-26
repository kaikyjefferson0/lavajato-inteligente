import { useQuery } from '@tanstack/react-query'
import { api } from './api'

export type Saude = { status: 'ok' }

export function useSaudeApi() {
  return useQuery({
    queryKey: ['saude'],
    queryFn: ({ signal }) => api.get<Saude>('/health', { sinal: signal }),
  })
}
