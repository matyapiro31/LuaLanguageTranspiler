-- select, next, raw*, unpack/pack, _G, _VERSION, collectgarbage
print("select #:", select("#", "a", "b", "c"))
print("select 2:", select(2, "a", "b", "c"))

local t = { 10, 20, 30 }
print("unpack:", table.unpack(t))
print("unpack range:", table.unpack(t, 2, 3))
print("global unpack:", unpack(t))

local p = table.pack("x", "y", "z")
print("pack n:", p.n, p[1], p[3])

print("rawget:", rawget(t, 1))
rawset(t, 4, 40)
print("rawset:", t[4], "#=" .. rawlen(t))
print("rawequal:", rawequal(t, t), rawequal(1, 2))

-- next iteration
local m = { a = 1 }
local k, v = next(m)
print("next:", k, v)
print("next end:", next(m, k))

-- _G access
_G.answer = 42
print("via _G:", answer, _G.answer)
print("version:", _VERSION)
print("gc:", collectgarbage("count") == 0)

-- iterate _G has print
print("has print in _G:", type(_G.print))
