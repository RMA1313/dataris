import { useQuery } from '@tanstack/react-query'
import { fetchSystemStatus } from './status'

export function useSystemStatus() {
  return useQuery({
    queryKey: ['system-status'],
    queryFn: ({ signal }) => fetchSystemStatus(signal),
    refetchInterval: 15_000,
  })
}
