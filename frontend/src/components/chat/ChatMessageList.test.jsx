import { describe, it, expect, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';

// CandlestickChart (pulled in transitively via ToolResultArtifact) evaluates
// themeStore/localStorage at module load; stub it to keep this test focused.
vi.mock('@/components/CandlestickChart', () => ({
  default: ({ symbol }) => <div data-chart={symbol} />,
}));

// ChatMessageList pulls messages/streaming state from the chat store; stub it
// with a single assistant markdown reply so we can assert dark-mode coverage.
vi.mock('@/stores/chatStore', () => ({
  default: () => ({
    messages: [
      {
        id: 'm1',
        role: 'assistant',
        content: '| col | col |\n| --- | --- |\n| a | b |',
        toolCalls: [],
      },
    ],
    isStreaming: false,
    error: null,
    clearError: () => {},
  }),
}));

import ChatMessageList from './ChatMessageList';

const render = () => renderToStaticMarkup(<ChatMessageList />);

describe('ChatMessageList dark-mode prose', () => {
  it('applies dark:prose-invert to assistant markdown so it is legible in dark mode', () => {
    const html = render();
    expect(html).toContain('<table');
    expect(html).toContain('dark:prose-invert');
  });
});
