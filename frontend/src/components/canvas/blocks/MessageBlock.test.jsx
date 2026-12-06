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

import { MemoryRouter } from 'react-router-dom';
import MessageBlock from './MessageBlock';

const render = (block) => renderToStaticMarkup(<MessageBlock block={block} />);
const renderInRouter = (block) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <MessageBlock block={block} />
    </MemoryRouter>
  );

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

describe('MessageBlock live steps (#310)', () => {
  it('renders the thinking trace in a collapsible block', () => {
    const html = render({
      role: 'assistant',
      content: { text: 'Answer', thinking: 'Weigh corporate vs treasury spreads.' },
    });
    expect(html).toContain('<details');
    expect(html).toContain('Thinking');
    expect(html).toContain('Weigh corporate vs treasury spreads.');
  });

  it('labels a tool call whose args are still streaming with its line count', () => {
    const html = render({
      role: 'assistant',
      content: {
        text: '',
        toolCalls: [{ tool: 'execute_python', tool_use_id: 't1', status: 'streaming', lines: 42 }],
      },
    });
    expect(html).toContain('Writing execute_python');
    expect(html).toContain('42 lines');
  });

  it('shows the activity text of a running call', () => {
    const html = render({
      role: 'assistant',
      content: {
        text: '',
        toolCalls: [{ tool: 'stocks', status: 'running', activity_text: 'Fetching history for LQD' }],
      },
    });
    expect(html).toContain('Fetching history for LQD');
  });
});

describe('MessageBlock notices (#312)', () => {
  it('shows a missing-config notice that points at Settings', () => {
    const html = renderInRouter({
      role: 'assistant',
      content: {
        text: '',
        notices: [{ kind: 'missing_config', tool: 'web_search', message: 'EXA_API_KEY not configured.' }],
      },
    });
    expect(html).toContain('role="alert"');
    expect(html).toContain('web_search');
    expect(html).toContain('Settings → API Keys');
  });
});

describe('MessageBlock subagents (#322)', () => {
  it('renders one row per child with its live state', () => {
    const html = render({
      role: 'assistant',
      content: {
        text: '',
        toolCalls: [
          {
            tool: 'delegate_task',
            status: 'running',
            subagents: [
              { goal: 'Fetch credit spreads', status: 'tool', tool: 'stocks', ok: true, steps: 2 },
              { goal: 'S&P 500 history', status: 'timed_out', steps: 1 },
            ],
          },
        ],
      },
    });
    expect(html).toContain('Fetch credit spreads');
    expect(html).toContain('used stocks');
    expect(html).toContain('S&amp;P 500 history');
    expect(html).toContain('timed out');
  });
});

describe('MessageBlock incomplete turns (#326)', () => {
  it('shows a stopped banner and does not crash on persisted tool calls without output', () => {
    const html = render({
      role: 'assistant',
      content: {
        text: '**Plan** ...',
        status: 'incomplete',
        reason: 'timeout',
        toolCalls: [{ tool: 'stocks', status: 'done', render_hint: 'chart', handle: 'r2' }],
      },
    });
    expect(html).toContain('Stopped');
    expect(html).toContain('timeout');
    expect(html).toContain('stocks');
  });
});

describe('MessageBlock turn errors (C190)', () => {
  it('a failed turn with no output says it could not answer and links to Settings', () => {
    const html = renderInRouter({
      role: 'assistant',
      content: {
        text: '',
        status: 'incomplete',
        reason: 'Your OpenRouter API key was rejected.',
        action: 'settings',
      },
    });
    expect(html).toContain("Couldn&#x27;t answer");
    expect(html).toContain('Your OpenRouter API key was rejected.');
    expect(html).toContain('href="/settings/api-keys"');
  });
});
