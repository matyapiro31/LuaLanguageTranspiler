-- metatables: __index, __newindex, OOP, operators, __call, __tostring
local Vec = {}
Vec.__index = Vec
function Vec.new(x, y) return setmetatable({ x = x, y = y }, Vec) end
function Vec.__add(a, b) return Vec.new(a.x + b.x, a.y + b.y) end
function Vec.__eq(a, b) return a.x == b.x and a.y == b.y end
function Vec.__lt(a, b) return (a.x^2 + a.y^2) < (b.x^2 + b.y^2) end
function Vec.__tostring(v) return "(" .. v.x .. ", " .. v.y .. ")" end
function Vec.__len(v) return 2 end
function Vec:mag2() return self.x * self.x + self.y * self.y end

local a = Vec.new(1, 2)
local b = Vec.new(3, 4)
print("add:", tostring(a + b))
print("eq:", a == Vec.new(1, 2), a == b)
print("lt:", a < b)
print("method:", a:mag2())
print("tostring:", tostring(a))
print("len:", #a)
print("getmeta:", getmetatable(a) == Vec)

-- __index as function
local proxy = setmetatable({}, {
  __index = function(t, k) return "default:" .. k end,
})
proxy.real = 5
print("proxy real:", proxy.real)
print("proxy missing:", proxy.missing)

-- __newindex as table redirect
local store = {}
local guarded = setmetatable({}, { __newindex = store })
guarded.x = 99
print("guarded:", rawget(guarded, "x"), store.x)

-- __call
local callable = setmetatable({}, { __call = function(self, n) return n * 10 end })
print("call:", callable(5))

-- inheritance chain
local Base = { greet = function() return "hi" end }
local Derived = setmetatable({}, { __index = Base })
local obj = setmetatable({}, { __index = Derived })
print("inherit:", obj.greet())

-- __concat
local C = setmetatable({}, { __concat = function(a, b) return "joined" end })
print("concat:", C .. "x")
