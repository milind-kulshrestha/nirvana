import { describe, it, expect, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';

// CandlestickChart (pulled in transitively via ToolResultArtifact) evaluates
// themeStore/localStorage at module load; stub it to keep this test focused.
vi.mock('@/components/CandlestickChart', () => ({
  default: ({ symbol }) => <div data-chart={symbol} />,
}));

// MessageBlock reads the chat store for streaming state; this test only cares
// about the prose container's dark-mode color coverage, so stub the store.
vi.mock('@/stores/chatStore', () => ({
  default: () => ({ isStreaming: false, messages: [] }),
}));

import MessageBlock from './MessageBlock';

const render = (block) => renderToStaticMarkup(<MessageBlock block={block} />);

describe('MessageBlock dark-mode prose', () => {
  it('applies dark:prose-invert so assistant markdown (tables/lists) is legible in dark mode', () => {
    const block = {
      role: 'assistant',
      content: { text: '| col | col |\n| --- | --- |\n| a | b |' },
    };
    const html = render(block);
    expect(html).toContain('<table');
    expect(html).toContain('dark:prose-invert');
  });
});
