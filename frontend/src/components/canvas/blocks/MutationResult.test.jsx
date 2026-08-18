import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { renderToStaticMarkup } from 'react-dom/server';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { sendMessage } = vi.hoisted(() => ({ sendMessage: vi.fn() }));

vi.mock('@/stores/chatStore', () => ({
  default: (selector) => selector({ sendMessage, isStreaming: false }),
}));

import MutationResult from './MutationResult';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const render = (toolCall) => renderToStaticMarkup(<MutationResult toolCall={toolCall} />);

async function mount(toolCall) {
  const container = document.createElement('div');
  const root = createRoot(container);
  await act(async () => {
    root.render(<MutationResult toolCall={toolCall} />);
  });
  return { container, root };
}

describe('MutationResult', () => {
  beforeEach(() => sendMessage.mockReset());

  it('shows an undo affordance on an executed watchlist mutation block', () => {
    const html = render({
      tool: 'watchlist',
      status: 'done',
      mutation_status: 'executed',
      output: JSON.stringify({ message: 'Added AAPL to Tech' }),
    });

    expect(html).toContain('Added AAPL to Tech');
    expect(html).toContain('Undo');
  });

  it('does not offer undo before the mutation is confirmed', () => {
    const html = render({
      tool: 'add_etf_symbol',
      status: 'done',
      mutation_status: 'pending_confirmation',
      output: JSON.stringify({ status: 'pending_confirmation' }),
    });

    expect(html).not.toContain('>Undo<');
  });

  it('reports an already-undone action as a no-op', () => {
    const html = render({
      tool: 'undo_last_action',
      status: 'done',
      mutation_status: 'executed',
      output: JSON.stringify({
        status: 'no_op',
        message: 'The last action has already been undone.',
      }),
    });

    expect(html).toContain('No change');
    expect(html).toContain('already been undone');
  });

  it('reports a non-invertible action clearly', () => {
    const html = render({
      tool: 'undo_last_action',
      status: 'done',
      mutation_status: 'failed',
      output: JSON.stringify({ error: "Action type 'save_view' is not invertible." }),
    });

    expect(html).toContain('not invertible');
    expect(html).not.toContain('>Undo<');
  });

  it('requests the destructive agent tool through a new user turn', async () => {
    const { container, root } = await mount({
      tool: 'remove_etf_symbol',
      status: 'done',
      mutation_status: 'executed',
      output: JSON.stringify({ symbol: 'QQQ', status: 'removed' }),
    });

    const button = [...container.querySelectorAll('button')].find(
      (candidate) => candidate.textContent === 'Undo',
    );
    await act(async () => button.click());

    expect(sendMessage).toHaveBeenCalledWith(
      'Undo the last agent mutation using undo_last_action.',
    );
    root.unmount();
  });
});
