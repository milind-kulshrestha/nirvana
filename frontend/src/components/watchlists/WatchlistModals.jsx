import { Button } from '../ui/button';
import { Input } from '../ui/input';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '../ui/dialog';
import ConfirmDialog from '../ConfirmDialog';

export default function WatchlistModals({
  watchlists,
  // Create
  showCreateModal,
  onCloseCreate,
  createName,
  onCreateNameChange,
  createError,
  onCreateSubmit,
  // Rename
  showRenameModal,
  onCloseRename,
  renameName,
  onRenameNameChange,
  renameError,
  onRenameSubmit,
  // Add stock (Boards view)
  addStockWlId,
  onCloseAddStock,
  addSymbol,
  onAddSymbolChange,
  addError,
  addingStock,
  onAddStockSubmit,
  // Delete
  pendingDeleteWl,
  onCloseDelete,
  onConfirmDelete,
}) {
  return (
    <>
      {/* Create Watchlist Modal */}
      <Dialog
        open={showCreateModal}
        onOpenChange={(open) => {
          if (!open) onCloseCreate();
        }}
      >
        <DialogContent>
          <form onSubmit={onCreateSubmit}>
            <DialogHeader>
              <DialogTitle>Create Watchlist</DialogTitle>
              <DialogDescription>
                Organize tickers by thesis, sector, or catalyst timeline.
              </DialogDescription>
            </DialogHeader>
            <div className="py-4">
              <label className="text-[10.5px] font-semibold tracking-[0.08em] uppercase block mb-1.5 text-muted-foreground">
                Watchlist Name
              </label>
              <Input
                value={createName}
                onChange={(e) => onCreateNameChange(e.target.value)}
                placeholder="e.g., AI Infrastructure, High Conviction"
                required
                maxLength={50}
                autoFocus
              />
              {createError && <p className="text-xs text-destructive mt-1.5">{createError}</p>}
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={onCloseCreate}>
                Cancel
              </Button>
              <Button type="submit">Create Watchlist</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Rename Watchlist Modal */}
      <Dialog
        open={!!showRenameModal}
        onOpenChange={(open) => {
          if (!open) onCloseRename();
        }}
      >
        <DialogContent>
          <form onSubmit={onRenameSubmit}>
            <DialogHeader>
              <DialogTitle>Rename Watchlist</DialogTitle>
              <DialogDescription>
                Enter a new name for &quot;{showRenameModal?.name}&quot;.
              </DialogDescription>
            </DialogHeader>
            <div className="py-4">
              <label className="text-[10.5px] font-semibold tracking-[0.08em] uppercase block mb-1.5 text-muted-foreground">
                New Name
              </label>
              <Input
                value={renameName}
                onChange={(e) => onRenameNameChange(e.target.value)}
                required
                maxLength={50}
                autoFocus
              />
              {renameError && <p className="text-xs text-destructive mt-1.5">{renameError}</p>}
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={onCloseRename}>
                Cancel
              </Button>
              <Button type="submit">Save Name</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Add Stock Modal (for Boards view) */}
      <Dialog
        open={!!addStockWlId}
        onOpenChange={(open) => {
          if (!open) onCloseAddStock();
        }}
      >
        <DialogContent>
          <form onSubmit={onAddStockSubmit}>
            <DialogHeader>
              <DialogTitle>Add Ticker</DialogTitle>
              <DialogDescription>
                Add a symbol to{' '}
                <strong>{watchlists.find((w) => w.id === addStockWlId)?.name}</strong>.
              </DialogDescription>
            </DialogHeader>
            <div className="py-4">
              <label className="text-[10.5px] font-semibold tracking-[0.08em] uppercase block mb-1.5 text-muted-foreground">
                Ticker Symbol
              </label>
              <Input
                value={addSymbol}
                onChange={(e) => onAddSymbolChange(e.target.value)}
                placeholder="e.g., AAPL, NVDA, MSFT"
                required
                maxLength={20}
                autoFocus
                className="font-mono uppercase"
              />
              {addError && <p className="text-xs text-destructive mt-1.5">{addError}</p>}
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={onCloseAddStock}>
                Cancel
              </Button>
              <Button type="submit" disabled={addingStock}>
                {addingStock ? 'Adding…' : 'Add Ticker'}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={pendingDeleteWl !== null}
        onOpenChange={(o) => !o && onCloseDelete()}
        title="Delete watchlist?"
        description={
          pendingDeleteWl
            ? `"${pendingDeleteWl.name}" and its tickers will be removed. This can't be undone.`
            : ''
        }
        onConfirm={() => onConfirmDelete(pendingDeleteWl)}
      />
    </>
  );
}
