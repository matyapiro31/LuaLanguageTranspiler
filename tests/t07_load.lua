-- load(): runtime compilation via embedded Lua-CSharp
local f = load("return 1 + 2")
print("load basic:", f())

local g = load("return 6 * 7, 'hi'")
print("load multi:", g())

-- syntax error -> nil + message
local bad, err = load("return ++")
print("load syntax:", bad, type(err))

-- loaded chunk reads/writes our globals (shared _ENV)
A = 100
load("A = A + 23")()
print("shared global:", A)

-- loaded chunk mutates a table created by compiled code
T = { 1, 2, 3 }
load("T[2] = 99")()
print("shared table:", T[1], T[2], T[3])

-- assert pattern used by the test suite
assert(load("return 5")() == 5)
print("OK")
