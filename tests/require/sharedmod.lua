local M = {}
function M.read() return SHARED end   -- reads a global set by main (shared _ENV)
return M
