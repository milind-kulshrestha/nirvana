import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, Routes, Route, useNavigate } from 'react-router-dom';
 
import React from 'react';

import ErrorBoundary from './ErrorBoundary';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

function Boom() {
  throw new Error('cost.toFixed is not a function');
}

function Safe() {
  return <div>safe page</div>;
}

let container;
let root;

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

describe('ErrorBoundary', () => {
  it('shows the fallback when a child throws', async () => {
    await act(async () => {
      root.render(
        <MemoryRouter initialEntries={['/boom']}>
          <ErrorBoundary>
            <Routes>
              <Route path="/boom" element={<Boom />} />
              <Route path="/safe" element={<Safe />} />
            </Routes>
          </ErrorBoundary>
        </MemoryRouter>,
      );
    });
    expect(container.textContent).toContain('Something went wrong');
  });

  // Regression for issue #47: once latched, the boundary trapped global
  // navigation — every route kept rendering the fallback. It must reset when
  // the route location changes so navigating away recovers the app.
  it('resets on navigation to another route', async () => {
    function Nav() {
      const navigate = useNavigate();
      return (
        <button onClick={() => navigate('/safe')}>go safe</button>
      );
    }

    await act(async () => {
      root.render(
        <MemoryRouter initialEntries={['/boom']}>
          <Nav />
          <ErrorBoundary>
            <Routes>
              <Route path="/boom" element={<Boom />} />
              <Route path="/safe" element={<Safe />} />
            </Routes>
          </ErrorBoundary>
        </MemoryRouter>,
      );
    });
    expect(container.textContent).toContain('Something went wrong');

    // Navigate to a healthy route — the boundary should clear and render it.
    await act(async () => {
      container.querySelector('button').click();
    });

    expect(container.textContent).toContain('safe page');
    expect(container.textContent).not.toContain('Something went wrong');
  });
});
