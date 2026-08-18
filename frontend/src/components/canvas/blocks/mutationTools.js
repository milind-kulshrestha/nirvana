const MUTATION_TOOLS = new Set([
  'watchlist',
  'add_etf_symbol',
  'remove_etf_symbol',
  'undo_last_action',
]);

export const isMutationTool = (toolName) => MUTATION_TOOLS.has(toolName);
