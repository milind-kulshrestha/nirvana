import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { createRoot } from 'react-dom/client';
import { act } from 'react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import Workspace from './pages/Workspace';
import AgentHub from './pages/AgentHub';

describe('Workspace + AgentHub boot smoke test', () => {
  beforeEach(() => {
    globalThis.fetch = vi.fn().mockImplementation(async (url) => {
      const s = String(url);
      if (s.includes('/api/inbox/pulse')) {
        return {
          ok: true,
          json: async () => ({
            unread_count: 0,
            pending_actions_count: 0,
            armed_alerts_count: 0,
            inbox: [],
            upcoming_events: [],
            latest_briefing: null,
            regime: null,
          }),
        };
      }
      return { ok: true, json: async () => [] };
    });
  });

  afterEach(() => {
    delete globalThis.fetch;
  });

  it('mounts Workspace and AgentHub without throwing', async () => {
    const container = document.createElement('div');
    document.body.appendChild(container);
    const root = createRoot(container);

    await act(async () => {
      root.render(
        <MemoryRouter initialEntries={['/']}>
          <Routes>
            <Route element={<Workspace />}>
              <Route index element={<AgentHub />} />
            </Route>
          </Routes>
        </MemoryRouter>,
      );
    });

    expect(container.textContent).toContain('Desk');
    await act(async () => {
      root.unmount();
    });
    container.remove();
  });
});
