import {
  Bot,
  Sparkles,
  FileText,
  Server,
  BookOpen,
  LayoutDashboard,
} from 'lucide-react';

export const FILE_FOLDERS = [
  { kind: 'agents', label: 'Agents', icon: Bot },
  { kind: 'skills', label: 'Skills', icon: Sparkles },
  { kind: 'custom-instructions', label: 'Instructions', icon: FileText },
  { kind: 'mcp-servers', label: 'MCP Servers', icon: Server },
  { kind: 'research', label: 'Research', icon: BookOpen },
  { kind: 'views', label: 'Views', icon: LayoutDashboard },
];

export const FOLDER_ICON_BY_KIND = Object.fromEntries(
  FILE_FOLDERS.map((f) => [f.kind, f.icon]),
);
