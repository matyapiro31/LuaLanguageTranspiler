local greet = require("greet")
print(greet.hello("world"))
print("version:", greet.version)
local g2 = require("greet")   -- cached, should NOT reload
print("same module:", g2 == greet)
print("OK")
