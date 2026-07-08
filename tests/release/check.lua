local f = load("return 1 + 2")
if f then print("LOAD:on:" .. tostring(f())) else print("LOAD:off") end
print("PLAIN:" .. ("hello"):sub(1, 3) .. ":" .. string.format("%d-%.2f", 5, 3.14159))
-- string patterns are pure C# now, so they work even without the interpreter
local g = (string.gsub("a1b2c3", "%d", "#"))
local m = string.match("key=val", "(%w+)=(%w+)")
print("PAT:" .. g .. ":" .. m)
