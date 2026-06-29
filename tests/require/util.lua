local M = {}
function M.add(a, b) return a + b end
M.name = ...           -- the module name passed by require
return M
