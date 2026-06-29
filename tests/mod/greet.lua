-- a require-able module
local M = {}
function M.hello(name) return "Hello, " .. name .. "!" end
M.version = "1.0"
print("[greet module loaded as '" .. ... .. "']")
return M
