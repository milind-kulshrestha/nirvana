import { useEffect, useMemo, useState } from 'react';
import { Sparkles, FileText, Server, Check } from 'lucide-react';
import useFilesStore from '../../stores/filesStore';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from '../ui/dialog';
import { Button } from '../ui/button';

function ToggleRow({ checked, onToggle, name, description, disabled }) {
  return (
    <button
      type="button"
      onClick={onToggle}
      disabled={disabled}
      className={`
        flex items-start gap-3 w-full text-left px-3 py-2 rounded-md transition-colors
        ${disabled
          ? 'cursor-not-allowed opacity-50'
          : 'hover:bg-muted cursor-pointer'}
      `}
    >
      <span
        className={`
          mt-0.5 flex items-center justify-center w-4 h-4 rounded border shrink-0
          ${checked
            ? 'bg-primary border-primary text-primary-foreground'
            : 'border-border bg-background'}
        `}
      >
        {checked && <Check className="h-3 w-3" strokeWidth={3} />}
      </span>
      <span className="flex-1 min-w-0">
        <span className="block text-sm text-foreground truncate">{name}</span>
        {description && (
          <span className="block text-xs text-muted-foreground line-clamp-2">
            {description}
          </span>
        )}
      </span>
    </button>
  );
}

function SectionHeader({ icon, label, count, tag }) {
  return (
    <div className="flex items-center gap-2 px-1 pb-1.5 mb-1 border-b border-border">
      {icon}
      <span className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
        {label}
      </span>
      {count != null && (
        <span className="text-[10px] text-muted-foreground/60 tabular-nums">
          {count}
        </span>
      )}
      {tag && (
        <span className="ml-auto text-[10px] text-muted-foreground/60 italic">
          {tag}
        </span>
      )}
    </div>
  );
}

function ConfigureToolsForm({
  onOpenChange,
  skills,
  instructions,
  mcpServers: selectedMcpServers,
  onApply,
}) {
  const skillCatalog = useFilesStore((s) => s.skills);
  const instructionCatalog = useFilesStore((s) => s['custom-instructions']);
  const mcpServers = useFilesStore((s) => s['mcp-servers']);
  const loadKind = useFilesStore((s) => s.loadKind);

  // Drafts snapshot the incoming selection on open; Cancel reverts, Apply commits.
  const [draftSkills, setDraftSkills] = useState(skills);
  const [draftInstructions, setDraftInstructions] = useState(instructions);
  const [draftMcp, setDraftMcp] = useState(() =>
    Array.isArray(selectedMcpServers)
      ? selectedMcpServers
      : mcpServers.filter((m) => m.enabled !== false).map((m) => m.slug),
  );
  const [mcpTouched, setMcpTouched] = useState(Array.isArray(selectedMcpServers));

  useEffect(() => {
    // Refresh from disk in case files changed since the sidebar last loaded.
    loadKind('skills');
    loadKind('custom-instructions');
    loadKind('mcp-servers');
  }, [loadKind]);

  const toggle = (list, setList, slug) => {
    if (list.includes(slug)) {
      setList(list.filter((s) => s !== slug));
    } else {
      setList([...list, slug]);
    }
  };

  const apply = () => {
    onApply(draftSkills, draftInstructions, mcpTouched ? draftMcp : undefined);
    onOpenChange(false);
  };

  const totalSelected =
    draftSkills.length +
    draftInstructions.length +
    (mcpTouched ? draftMcp.length : 0);

  const sortedSkills = useMemo(
    () => [...skillCatalog].sort((a, b) => a.name.localeCompare(b.name)),
    [skillCatalog],
  );
  const sortedInstructions = useMemo(
    () => [...instructionCatalog].sort((a, b) => a.name.localeCompare(b.name)),
    [instructionCatalog],
  );

  return (
    <DialogContent className="max-w-lg max-h-[80vh] flex flex-col">
        <DialogHeader>
          <DialogTitle>Configure tools</DialogTitle>
          <DialogDescription>
            Pick the skills and instructions this thread should use. Defaults
            come from the selected agent; you can override them per thread.
          </DialogDescription>
        </DialogHeader>

        <div className="flex-1 overflow-y-auto -mx-2 px-2 space-y-5 py-2">
          {/* Skills */}
          <section>
            <SectionHeader
              icon={<Sparkles className="h-3.5 w-3.5 text-muted-foreground" strokeWidth={1.75} />}
              label="Skills"
              count={sortedSkills.length}
            />
            {sortedSkills.length === 0 && (
              <p className="px-3 py-2 text-xs italic text-muted-foreground/60">
                No skills installed yet.
              </p>
            )}
            <div className="space-y-0.5">
              {sortedSkills.map((s) => (
                <ToggleRow
                  key={s.slug}
                  checked={draftSkills.includes(s.slug)}
                  onToggle={() => toggle(draftSkills, setDraftSkills, s.slug)}
                  name={s.name || s.slug}
                  description={s.description}
                />
              ))}
            </div>
          </section>

          {/* Custom instructions */}
          <section>
            <SectionHeader
              icon={<FileText className="h-3.5 w-3.5 text-muted-foreground" strokeWidth={1.75} />}
              label="Custom instructions"
              count={sortedInstructions.length}
            />
            {sortedInstructions.length === 0 && (
              <p className="px-3 py-2 text-xs italic text-muted-foreground/60">
                No instructions installed yet.
              </p>
            )}
            <div className="space-y-0.5">
              {sortedInstructions.map((c) => (
                <ToggleRow
                  key={c.slug}
                  checked={draftInstructions.includes(c.slug)}
                  onToggle={() =>
                    toggle(draftInstructions, setDraftInstructions, c.slug)
                  }
                  name={c.name || c.slug}
                  description={c.description}
                />
              ))}
            </div>
          </section>

          {/* MCP servers */}
          <section>
            <SectionHeader
              icon={<Server className="h-3.5 w-3.5 text-muted-foreground" strokeWidth={1.75} />}
              label="MCP servers"
              count={mcpServers.length}
              tag={mcpTouched ? 'Scoped to thread' : 'All enabled'}
            />
            {mcpServers.length === 0 && (
              <p className="px-3 py-2 text-xs italic text-muted-foreground/60">
                No MCP servers configured yet.
              </p>
            )}
            <div className="space-y-0.5">
              {mcpServers.map((m) => {
                const isDisabled = m.enabled === false;
                const checked = !isDisabled && (mcpTouched ? draftMcp.includes(m.slug) : true);
                return (
                  <ToggleRow
                    key={m.slug || m.name}
                    checked={checked}
                    onToggle={() => {
                      const base = mcpTouched
                        ? draftMcp
                        : mcpServers
                            .filter((s) => s.enabled !== false)
                            .map((s) => s.slug);
                      setMcpTouched(true);
                      toggle(base, setDraftMcp, m.slug);
                    }}
                    name={m.name || m.slug}
                    description={
                      isDisabled
                        ? `${m.description || ''} (disabled in config)`.trim()
                        : m.description
                    }
                    disabled={isDisabled}
                  />
                );
              })}
            </div>
          </section>
        </div>

        <DialogFooter className="mt-2 flex items-center justify-between gap-3 sm:justify-between">
          <span className="text-xs text-muted-foreground">
            {totalSelected === 0
              ? 'Nothing selected'
              : `${totalSelected} selected`}
          </span>
          <div className="flex items-center gap-2">
            <Button variant="ghost" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button onClick={apply}>Apply</Button>
          </div>
        </DialogFooter>
      </DialogContent>
  );
}

export default function ConfigureToolsModal({
  open,
  onOpenChange,
  skills,
  instructions,
  mcpServers = null,
  onApply,
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      {open && (
        <ConfigureToolsForm
          onOpenChange={onOpenChange}
          skills={skills}
          instructions={instructions}
          mcpServers={mcpServers}
          onApply={onApply}
        />
      )}
    </Dialog>
  );
}
