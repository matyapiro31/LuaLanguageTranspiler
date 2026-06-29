local util = require("util")
assert(util.add(2, 3) == 5)
assert(util.name == "util")
local u2 = require("util")
assert(u2 == util)                       -- cached: same instance

local n = require("numbermod")
assert(n == 42)                          -- non-table module value

assert(require("math") == math)          -- built-in libs still work

local s = require("sub")
assert(s.viaUtil(4, 5) == 9)             -- nested require

local au = require("app.util")
assert(au.tag == "app.util")             -- dotted module name

SHARED = 100
local sg = require("sharedmod")
assert(sg.read() == 100)                 -- module shares globals via _ENV

local mi = moduleinfo("util")            -- ModuleInfo debug class, surfaced to Lua
assert(mi and mi.name == "util" and mi.loaded == true and mi.count >= 2)
assert(moduleinfo("no_such_module") == nil)

print("REQUIRE OK")
