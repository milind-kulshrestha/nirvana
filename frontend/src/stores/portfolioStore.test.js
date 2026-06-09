import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';

describe('portfolioStore', () => {
  beforeEach(() => {
    vi.resetModules();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('updateAccountType PATCHes the account then refetches positions', async () => {
    const { default: usePortfolioStore } = await import('./portfolioStore');

    const fetchMock = vi
      .fn()
      // PATCH /accounts/{number}
      .mockResolvedValueOnce({ ok: true, json: async () => ({ updated: 1 }) })
      // fetchPositions -> GET /positions
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          accounts: [{ number: 'X1', name: 'Jane Roth IRA', type: 'Rollover IRA' }],
          positions: [],
        }),
      });
    vi.stubGlobal('fetch', fetchMock);

    await usePortfolioStore.getState().updateAccountType('X1', 'Rollover IRA');

    const patchCall = fetchMock.mock.calls[0];
    expect(patchCall[0]).toContain('/api/portfolio/accounts/X1');
    expect(patchCall[1].method).toBe('PATCH');
    expect(JSON.parse(patchCall[1].body)).toEqual({ account_type: 'Rollover IRA' });

    // fetchPositions was called and updated state
    expect(usePortfolioStore.getState().accounts[0].type).toBe('Rollover IRA');
  });
});
