import { useEffect, useState } from 'react';
import { ChevronDown, Bot, Cpu, Wrench } from 'lucide-react';
import useChatStore from '../../stores/chatStore';
import useFilesStore from '../../stores/filesStore';
import { API_BASE } from '../../config';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
  DropdownMenuSeparator,
} from '../ui/dropdown-menu';
import ConfigureToolsModal from './ConfigureToolsModal';

const CHIP_CLS =
  'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border border-border bg-background text-xs text-foreground hover:bg-muted transition-colors disabled:opacity-50 disabled:cursor-not-allowed';

export default function CompositionChips() {
  const {
    selectedAgent,
    setSelectedAgent,
    selectedModel,
    setSelectedModel,
    selectedSkills,
    selectedInstructions,
    isStreaming,
  } = useChatStore();

  const agents = useFilesStore((s) => s.agents);
  const loadKind = useFilesStore((s) => s.loadKind);

  const [models, setModels] = useState([]);
  const [toolsOpen, setToolsOpen] = useState(false);

  useEffect(() => {
    // filesStore is the source of truth for agents; trigger a load if the
    // sidebar hasn't already populated it.
    loadKind('agents');
    fetch(`${API_BASE}/api/settings/models`, { credentials: 'include' })
      .then((r) => (r.ok ? r.json() : []))
      .then(setModels)
      .catch(() => {});
  }, [loadKind]);

  const totalTools = selectedSkills.length + selectedInstructions.length;

  const currentAgent = agents.find((a) => a.slug === selectedAgent);
  const agentLabel = currentAgent ? currentAgent.name : 'No agent';
  const currentModel = models.find((m) => m.id === selectedModel);
  const modelLabel = currentModel ? currentModel.display_name : selectedModel;

  return (
    <div className="flex items-center gap-2 mt-2">
      <DropdownMenu>
        <DropdownMenuTrigger asChild disabled={isStreaming}>
          <button type="button" disabled={isStreaming} className={CHIP_CLS}>
            <Bot className="h-3 w-3 text-muted-foreground" />
            <span>{agentLabel}</span>
            <ChevronDown className="h-3 w-3 text-muted-foreground" />
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="max-h-72 overflow-y-auto">
          <DropdownMenuItem
            onSelect={() => setSelectedAgent(null)}
            className={!selectedAgent ? 'bg-muted' : ''}
          >
            No agent
            <span className="ml-2 text-[10px] text-muted-foreground">plain LLM</span>
          </DropdownMenuItem>
          {agents.length > 0 && <DropdownMenuSeparator />}
          {agents.map((a) => (
            <DropdownMenuItem
              key={a.slug}
              onSelect={() => setSelectedAgent(a.slug, a)}
              className={selectedAgent === a.slug ? 'bg-muted' : ''}
            >
              <div className="flex flex-col">
                <span>{a.name}</span>
                {a.description && (
                  <span className="text-[10px] text-muted-foreground line-clamp-1">
                    {a.description}
                  </span>
                )}
              </div>
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>

      <DropdownMenu>
        <DropdownMenuTrigger asChild disabled={isStreaming}>
          <button type="button" disabled={isStreaming} className={CHIP_CLS}>
            <Cpu className="h-3 w-3 text-muted-foreground" />
            <span>{modelLabel}</span>
            <ChevronDown className="h-3 w-3 text-muted-foreground" />
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="max-h-72 overflow-y-auto">
          {models.map((m) => (
            <DropdownMenuItem
              key={m.id}
              onSelect={() => setSelectedModel(m.id)}
              className={selectedModel === m.id ? 'bg-muted' : ''}
            >
              {m.display_name}
              <span className="ml-2 text-[10px] text-muted-foreground">{m.provider}</span>
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>

      <button
        type="button"
        onClick={() => setToolsOpen(true)}
        disabled={isStreaming}
        title="Configure skills and custom instructions"
        className={CHIP_CLS}
      >
        <Wrench className="h-3 w-3 text-muted-foreground" />
        <span>Tools</span>
        {totalTools > 0 && (
          <span className="inline-flex items-center justify-center min-w-[16px] h-4 px-1 rounded-full bg-primary/15 text-primary text-[10px] font-semibold tabular-nums">
            {totalTools}
          </span>
        )}
      </button>

      <ConfigureToolsModal open={toolsOpen} onOpenChange={setToolsOpen} />
    </div>
  );
}
