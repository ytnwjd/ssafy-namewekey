import { beforeEach, describe, expect, it, vi } from 'vitest'
import client from '@/api/client'
import { fetchBlueskyMentions } from '@/api/trends'

vi.mock('@/api/client', () => ({
  default: { get: vi.fn() },
}))

describe('Bluesky mentions availability guard', () => {
  const asOf = '2026-12-21T03:55:00Z'
  const signal = new AbortController().signal

  beforeEach(() => {
    vi.resetAllMocks()
  })

  it.each(['unavailable', 'empty'])('skips mentions when status is %s', async (status) => {
    client.get.mockResolvedValueOnce({
      status,
      asOf,
      latestBucket: null,
    })

    const result = await fetchBlueskyMentions('24h', signal)

    expect(result).toMatchObject({
      status,
      period: '24h',
      asOf,
      results: [],
    })
    expect(client.get).toHaveBeenCalledTimes(1)
    expect(client.get).toHaveBeenCalledWith('/trends/bluesky/status/', {
      signal,
      timeout: 15_000,
    })
  })

  it.each(['available', 'stale'])('fetches mentions when status is %s', async (status) => {
    const results = [{ skillId: '101', name: 'Kafka', mentionCount: 10 }]

    client.get
      .mockResolvedValueOnce({ status, asOf })
      .mockResolvedValueOnce({ period: '7d', asOf, results })

    const result = await fetchBlueskyMentions('7d', signal)

    expect(result).toMatchObject({ status, period: '7d', results })
    expect(client.get).toHaveBeenCalledTimes(2)
    expect(client.get).toHaveBeenNthCalledWith(2, '/trends/bluesky/mentions/', {
      signal,
      timeout: 15_000,
      params: { period: '7d' },
    })
  })

  it('does not fetch mentions when status request fails', async () => {
    const failure = new Error('Status request failed')
    client.get.mockRejectedValueOnce(failure)

    await expect(fetchBlueskyMentions('1h', signal)).rejects.toBe(failure)
    expect(client.get).toHaveBeenCalledTimes(1)
  })

  it('propagates mentions request failures', async () => {
    const failure = new Error('Mentions request failed')

    client.get.mockResolvedValueOnce({ status: 'available', asOf }).mockRejectedValueOnce(failure)

    await expect(fetchBlueskyMentions('1h', signal)).rejects.toBe(failure)
    expect(client.get).toHaveBeenCalledTimes(2)
  })
})
