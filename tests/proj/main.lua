local util = require("util")
local appstr = require("app.strings")     -- sub-package: app/strings.lua -> app.strings.dll
print("double:", util.double(21))
print("shout:", appstr.shout("hi"))
print("who:", appstr.who)
local info = moduleinfo("app.strings")    -- the ModuleInfo debug class, via Lua
print("info:", info.name, info.loaded, info.assembly, "count=" .. info.count)
require("app.strings")                     -- bump load count (cached)
print("count now:", moduleinfo("app.strings").count)
print("PROJECT OK")
