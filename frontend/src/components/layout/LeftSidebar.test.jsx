import { describe, it, expect, vi, beforeEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import React from 'react';
import { MemoryRouter } from 'react-router-dom';

// happy-dom in this config ships no localStorage; the sibling stores imported by
// LeftSidebar read it at module-eval. vi.hoisted runs before the static imports,
// so the stub is in place by the time chatStore et al. evaluate.
vi.hoisted(() => {
  const lsStore = {};
  Object.defineProperty(globalThis, 'localStorage', {
    value: {
      getItem: (k) => lsStore[k] ?? null,
      setItem: (k, v) => {
        lsStore[k] = String(v);
      },
      removeItem: (k) => {
        delete lsStore[k];
      },
    },
    writable: true,
  });
});

// Capture navigate() calls while keeping the real MemoryRouter (for useLocation).
const navigate = vi.fn();
vi.mock('react-router-dom', async (importOriginal) => {
  const actual = await importOriginal();
  return { ...actual, useNavigate: () => navigate };
});

// pinsStore is a zustand hook used with selectors; stub it so the row renders
// without touching localStorage or real pin state.
vi.mock('../../stores/pinsStore', () => ({
  default: (selector) =>
    selector({
      isFilePinned: () => false,
      pinFile: () => {},
      unpinFile: () => {},
    }),
}));

import { FileRow } from './LeftSidebar';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

async function mountRow(kind, item) {
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  await act(async () => {
    root.render(
      <MemoryRouter>
        <FileRow
          kind={kind}
          item={item}
          collapsed={false}
          onRename={() => {}}
          onDuplicate={() => {}}
          onDelete={() => {}}
        />
      </MemoryRouter>,
    );
  });
  return {
    container,
    unmount: () =>
      act(async () => {
        root.unmount();
        container.remove();
      }),
  };
}

describe('FileRow navigation (GH #70 — Library rows open the JSON editor)', () => {
  beforeEach(() => {
    navigate.mockClear();
  });

  it('routes a "views" item to the JSON editor, not the rendered dashboard', async () => {
    const { container, unmount } = await mountRow('views', {
      slug: 'semis',
      name: 'Semis',
    });
    const button = container.querySelector('button');
    await act(async () => {
      button.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
    expect(navigate).toHaveBeenCalledWith('/files/views/semis');
    expect(navigate).not.toHaveBeenCalledWith('/views/semis');
    await unmount();
  });

  it('keeps non-view kinds on the JSON editor route', async () => {
    const { container, unmount } = await mountRow('research', {
      slug: 'aapl',
      name: 'AAPL',
    });
    const button = container.querySelector('button');
    await act(async () => {
      button.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
    expect(navigate).toHaveBeenCalledWith('/files/research/aapl');
    await unmount();
  });

  it('marks a "views" row active when its JSON editor route is current', async () => {
    const container = document.createElement('div');
    document.body.appendChild(container);
    const root = createRoot(container);
    await act(async () => {
      root.render(
        <MemoryRouter initialEntries={['/files/views/semis']}>
          <FileRow
            kind="views"
            item={{ slug: 'semis', name: 'Semis' }}
            collapsed={false}
            onRename={() => {}}
            onDuplicate={() => {}}
            onDelete={() => {}}
          />
        </MemoryRouter>,
      );
    });
    // Active rows carry the primary highlight classes.
    const button = container.querySelector('button');
    expect(button.className).toContain('text-primary');
    await act(async () => {
      root.unmount();
      container.remove();
    });
  });
});
