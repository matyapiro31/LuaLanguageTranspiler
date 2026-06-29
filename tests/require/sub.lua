local u = require("util")   -- a module that requires another module
local M = {}
function M.viaUtil(a, b) return u.add(a, b) end
return M
