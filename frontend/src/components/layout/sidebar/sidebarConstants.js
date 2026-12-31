import {
  Bot,
  Sparkles,
  FileText,
  Server,
  BookOpen,
  LayoutDashboard,
  Settings2,
  Cpu,
  KeyRound,
  Database,
  Activity,
  Rss,
  Shield,
  Webhook,
  HeartPulse,
} from 'lucide-react';

export const FILE_FOLDERS = [
  { kind: 'agents', label: 'Agents', icon: Bot },
  { kind: 'skills', label: 'Skills', icon: Sparkles },
  { kind: 'custom-instructions', label: 'Instructions', icon: FileText },
  { kind: 'mcp-servers', label: 'MCP Servers', icon: Server },
  { kind: 'research', label: 'Research', icon: BookOpen },
  { kind: 'views', label: 'Views', icon: LayoutDashboard },
];

export const CONFIG_FOLDER = {
  kind: 'config',
  label: 'Config',
  icon: Settings2,
};

export const CONFIG_ICON_BY_SLUG = {
  models: Cpu,
  'api-configs': KeyRound,
  'financial-data': Database,
  'market-internals': Activity,
  'news-feeds': Rss,
  permissions: Shield,
  hooks: Webhook,
  heartbeat: HeartPulse,
};

export const FOLDER_ICON_BY_KIND = Object.fromEntries([
  ...FILE_FOLDERS.map((f) => [f.kind, f.icon]),
  [CONFIG_FOLDER.kind, CONFIG_FOLDER.icon],
]);
