-- Transpiler error-control test: unlike errors.lua (which load()s strings into
-- the Lua-CSharp interpreter), every scenario here is compiled DIRECTLY by the
-- transpiler, so it exercises OUR runtime's error messages.
print("testing transpiler errors")

-- run f, return its error message (or false if it did not error)
local function doit(f)
  local ok, msg = pcall(f)
  return (not ok) and msg
end

local function checkmessage(f, msg)
  local m = doit(f)
  assert(m, "expected an error but none was raised")
  assert(string.find(m, msg, 1, true),
         "message ["..tostring(m).."] does not contain ["..msg.."]")
end

-- ---- attempt to call ----
bbbb = 2
checkmessage(function() return math.sin(3) + bbbb(3) end, "global 'bbbb'")
checkmessage(function() local a, bbbb = 2, 3; return math.sin(1) and bbbb(3) end, "local 'bbbb'")
checkmessage(function() local a = {}; return a:bbbb(3) end, "method 'bbbb'")
checkmessage(function() local a = {}; return a.bbbb(3) end, "field 'bbbb'")
checkmessage(function() local a, b, c; return (function() a = bxx(1) end)() end, "global 'bxx'")
checkmessage(function() local up; return (function() return up() end)() end, "upvalue 'up'")

-- ---- attempt to index ----
aaa = nil
checkmessage(function() return aaa.bbb end, "global 'aaa'")
checkmessage(function() local aaa = {bbb = 1}; return aaa.bbb.ddd end, "field 'bbb'")
checkmessage(function() local a; return a.b end, "local 'a'")
checkmessage(function() local up; return (function() return up.x end)() end, "upvalue 'up'")

-- ---- attempt to perform arithmetic ----
checkmessage(function() local a, b, c; return (function() return b + 1 end)() end, "upvalue 'b'")
checkmessage(function() b = 1; local aaa = 'a'; return aaa + b end, "local 'aaa'")
checkmessage(function() aaa = {}; return 3 / aaa end, "global 'aaa'")
checkmessage(function() aaa = '2'; b = nil; return aaa * b end, "global 'b'")
checkmessage(function() aaa = {}; return -aaa end, "global 'aaa'")
checkmessage(function() return 1 + nil end, "nil value")
checkmessage(function() return {} + 1 end, "table value")

-- ---- attempt to concatenate ----
checkmessage(function() return (1) .. {} end, "a table value")
checkmessage(function() return print .. "a" end, "concatenate")
checkmessage(function() local x; return "a" .. x end, "nil value")

-- ---- length ----
checkmessage(function() return #nil end, "nil value")
checkmessage(function() local n; return #n end, "local 'n'")

-- ---- comparison ----
checkmessage(function() return print < 10 end, "function")
checkmessage(function() return print < print end, "two function")
checkmessage(function() return 1 < "a" end, "compare")

-- ---- assignment index (set) ----
nadaX = nil
checkmessage(function() nadaX.y = 1 end, "global 'nadaX'")
checkmessage(function() local a; a.b = 1 end, "local 'a'")
checkmessage(function() local t = {}; t.foo.bar = 1 end, "field 'foo'")

-- ---- numeric 'for' control values must be numbers ----
checkmessage(function() for i = "x", 10 do end end, "'for' initial value must be a number")
checkmessage(function() for i = 1, "x" do end end, "'for' limit must be a number")
checkmessage(function() for i = 1, 10, "x" do end end, "'for' step must be a number")

-- ---- index with a non-constant (dynamic) key ----
-- the indexed object is still described (its name), the key is not a constant
checkmessage(function() local k = "foo"; local a = nil; return a[k] end, "local 'a'")
checkmessage(function() local k = 1; return nadaX[k] end, "global 'nadaX'")
-- indexing the *result* of a dynamic-key index uses field '?' (unknown field)
checkmessage(function() local t = {}; local k = "x"; return t[k].y end, "field '?'")
checkmessage(function() local t = {}; local k = "x"; t[k].y = 1 end, "field '?'")

print("OK")
