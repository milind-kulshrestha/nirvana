import { RotateCcw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import useChatStore from '@/stores/chatStore';

function parseOutput(output) {
  if (typeof output !== 'string') return output || {};
  try {
    return JSON.parse(output);
  } catch {
    return { message: output };
  }
}

function resultMessage(toolCall, output) {
  if (output.message) return output.message;
  if (output.error) return output.error;
  if (output.symbol && output.status) return `${output.symbol} ${output.status}`;
  if (toolCall.mutation_status === 'pending_confirmation') return 'Awaiting confirmation';
  return toolCall.tool.replaceAll('_', ' ');
}

export default function MutationResult({ toolCall }) {
  const sendMessage = useChatStore((state) => state.sendMessage);
  const isStreaming = useChatStore((state) => state.isStreaming);
  const output = parseOutput(toolCall.output);
  const isUndo = toolCall.tool === 'undo_last_action';
  const isError = Boolean(output.error) || toolCall.mutation_status === 'failed';
  const isNoOp = output.status === 'no_op';
  const canUndo =
    !isUndo &&
    !isError &&
    (toolCall.mutation_status === 'executed' ||
      (toolCall.action_id == null && output.status !== 'pending_confirmation'));

  return (
    <div className="flex items-center justify-between gap-3 rounded-lg border border-border bg-muted/30 px-3 py-2 text-xs">
      <div className="min-w-0">
        <div
          className={
            isError
              ? 'font-medium text-destructive'
              : isNoOp
                ? 'font-medium text-muted-foreground'
                : 'font-medium text-foreground'
          }
        >
          {isError ? 'Undo unavailable' : isNoOp ? 'No change' : 'State updated'}
        </div>
        <div className="truncate text-muted-foreground">
          {resultMessage(toolCall, output)}
        </div>
      </div>
      {canUndo && (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          disabled={isStreaming}
          onClick={() =>
            sendMessage('Undo the last agent mutation using undo_last_action.')
          }
          className="shrink-0 text-muted-foreground hover:text-foreground"
          title="Request undo confirmation"
        >
          <RotateCcw />
          Undo
        </Button>
      )}
    </div>
  );
}
