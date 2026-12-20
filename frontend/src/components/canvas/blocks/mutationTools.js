const MUTATION_TOOLS = new Set([
  'watchlist',
  'alerts',
  'undo_last_action',
]);

export const isMutationTool = (toolName) => MUTATION_TOOLS.has(toolName);
