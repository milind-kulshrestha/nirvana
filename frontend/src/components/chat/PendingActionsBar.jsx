import { useState } from 'react';
import useChatStore from '../../stores/chatStore';
import MarkdownBlock from '../blocks/MarkdownBlock';

// Rich preview for an action's tool input: research bodies render as
// markdown (what the user is really approving), everything else as
// pretty-printed JSON.
function ActionPreview({ action }) {
  const payload = action.payload;
  if (payload == null) return null;

  // save_research / save_view folded into workspace(operation="save") (#217/#223):
  // a research save carries template="research" + a markdown body; a plain view
  // save carries a composed `view` dict. Branch on the payload, not action_type.
  const isResearchSave =
    payload.operation === 'save' && payload.template === 'research';
  if (isResearchSave && typeof payload.body === 'string') {
    return (
      <div className="rounded-lg border border-border bg-card px-3 py-2 max-h-80 overflow-y-auto">
        <div className="text-[10px] font-mono text-muted-foreground mb-1.5">
          {payload.symbol}
          {payload.conviction ? ` · ${payload.conviction} conviction` : ''}
        </div>
        <MarkdownBlock block={{ kind: 'markdown', content: payload.body }} />
      </div>
    );
  }

  const json = JSON.stringify(
    payload.operation === 'save' && payload.view ? payload.view : payload,
    null,
    2,
  );
  return (
    <pre className="rounded-lg border border-border bg-card px-3 py-2 text-[11px] font-mono text-muted-foreground whitespace-pre-wrap break-all max-h-80 overflow-y-auto">
      {json}
    </pre>
  );
}

export default function PendingActionsBar() {
  const pendingActions = useChatStore((s) => s.pendingActions);
  const confirmAction = useChatStore((s) => s.confirmAction);
  const rejectAction = useChatStore((s) => s.rejectAction);
  const actionStates = useChatStore((s) => s.actionStates);
  const activeStream = useChatStore((s) => s.activeStream);
  const [openDetails, setOpenDetails] = useState({});

  if (pendingActions.length === 0) return null;

  return (
    <div className="px-6 py-3 space-y-3">
      {pendingActions.map((action) => {
        const state = actionStates[action.id]; // 'confirming' | 'rejecting' | undefined
        const resolving = state != null;
        // While any operation owns the stream, no card may start a new one
        // (serialization, #232) — so its controls are disabled too.
        const locked = resolving || activeStream != null;
        return (
        <div key={action.id} className="max-w-[720px] mx-auto bg-warning/10 border border-warning/20 rounded-xl p-4">
          <p className="text-sm font-medium text-warning mb-1">Action Requires Confirmation</p>
          <p className="text-sm text-foreground mb-3">{action.description}</p>
          {action.payload != null && (
            <div className="mb-3">
              <button
                onClick={() =>
                  setOpenDetails((s) => ({ ...s, [action.id]: !s[action.id] }))
                }
                className="text-[11px] font-mono text-muted-foreground hover:text-foreground transition-colors"
              >
                {openDetails[action.id] ? '▾ Hide details' : '▸ Details'}
              </button>
              {openDetails[action.id] && (
                <div className="mt-2">
                  <ActionPreview action={action} />
                </div>
              )}
            </div>
          )}
          <div className="flex gap-2">
            <button
              onClick={() => confirmAction(action.id)}
              disabled={locked}
              className="flex-1 bg-success hover:bg-success/90 text-white text-sm font-medium py-1.5 px-3 rounded-lg transition-colors duration-fast active:scale-[0.98] disabled:opacity-50 disabled:pointer-events-none"
            >
              {state === 'confirming' ? 'Approving…' : 'Approve'}
            </button>
            <button
              onClick={() => rejectAction(action.id)}
              disabled={locked}
              className="flex-1 bg-secondary hover:bg-secondary/80 text-secondary-foreground text-sm font-medium py-1.5 px-3 rounded-lg transition-colors duration-fast active:scale-[0.98] disabled:opacity-50 disabled:pointer-events-none"
            >
              {state === 'rejecting' ? 'Rejecting…' : 'Reject'}
            </button>
          </div>
        </div>
        );
      })}
    </div>
  );
}
