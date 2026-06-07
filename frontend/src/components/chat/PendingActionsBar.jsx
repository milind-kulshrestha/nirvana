import useChatStore from '../../stores/chatStore';

export default function PendingActionsBar() {
  const pendingActions = useChatStore((s) => s.pendingActions);
  const confirmAction = useChatStore((s) => s.confirmAction);
  const rejectAction = useChatStore((s) => s.rejectAction);

  if (pendingActions.length === 0) return null;

  return (
    <div className="px-6 py-3 space-y-3">
      {pendingActions.map((action) => (
        <div key={action.id} className="max-w-[720px] mx-auto bg-warning/10 border border-warning/20 rounded-xl p-4">
          <p className="text-sm font-medium text-warning mb-1">Action Requires Confirmation</p>
          <p className="text-sm text-foreground mb-3">{action.description}</p>
          <div className="flex gap-2">
            <button
              onClick={() => confirmAction(action.id)}
              className="flex-1 bg-success hover:bg-success/90 text-white text-sm font-medium py-1.5 px-3 rounded-lg transition-colors duration-fast active:scale-[0.98]"
            >
              Approve
            </button>
            <button
              onClick={() => rejectAction(action.id)}
              className="flex-1 bg-secondary hover:bg-secondary/80 text-secondary-foreground text-sm font-medium py-1.5 px-3 rounded-lg transition-colors duration-fast active:scale-[0.98]"
            >
              Reject
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}
