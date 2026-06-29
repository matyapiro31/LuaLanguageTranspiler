-- pcall / error / assert / xpcall
local ok, err = pcall(function() error("boom") end)
print("pcall err:", ok, err)

local ok2, v = pcall(function() return 1 + 2 end)
print("pcall ok:", ok2, v)

-- error with a non-string value
local ok3, e3 = pcall(function() error({ code = 42 }) end)
print("pcall table err:", ok3, type(e3), e3.code)

-- runtime error caught by pcall
local ok4, e4 = pcall(function() local x = nil; return x.y end)
print("pcall runtime:", ok4, type(e4))

-- pcall passes args and returns multiple values
local ok5, a, b = pcall(function(x, y) return x + y, x * y end, 3, 4)
print("pcall multi:", ok5, a, b)

-- assert with custom message
local ok6, e6 = pcall(function() assert(false, "custom message") end)
print("assert msg:", ok6, e6)

-- assert passes through values when truthy
print("assert pass:", assert(10, "unused"))

-- xpcall with handler
local ok7, h = xpcall(function() error("xfail") end, function(m) return "handled: " .. m end)
print("xpcall:", ok7, h)

-- nested pcall
local ok8, e8 = pcall(function()
  local inner_ok, inner_err = pcall(function() error("inner") end)
  assert(not inner_ok)
  error("outer after " .. inner_err)
end)
print("nested:", ok8, e8)
