-- functions, recursion, closures, multiple returns, varargs, generic for
local function add(a, b)
  return a + b
end
print("add:", add(3, 4))

local function fib(n)
  if n < 2 then return n end
  return fib(n - 1) + fib(n - 2)
end
print("fib(10):", fib(10))

-- closures capturing upvalues
local function counter()
  local c = 0
  return function()
    c = c + 1
    return c
  end
end
local next1 = counter()
local next2 = counter()
print("counter:", next1(), next1(), next1(), next2())

-- multiple return values
local function minmax(a, b)
  if a < b then return a, b else return b, a end
end
local lo, hi = minmax(8, 3)
print("minmax:", lo, hi)

-- multiple assignment from call, and call expansion as args
print("expand:", minmax(5, 9))

-- varargs
local function sum(...)
  local s = 0
  for _, v in ipairs({...}) do
    s = s + v
  end
  return s
end
print("vararg sum:", sum(1, 2, 3, 4, 5))

local function pack(...)
  return {...}
end
local t = pack("a", "b", "c")
print("packed len:", #t, t[1], t[3])

-- method calls
local obj = { value = 42 }
function obj:get() return self.value end
function obj.set(self, v) self.value = v end
print("method get:", obj:get())
obj:set(100)
print("after set:", obj:get())

-- generic for over a table with pairs
local map = { x = 1, y = 2, z = 3 }
local total = 0
for k, v in pairs(map) do
  total = total + v
end
print("pairs total:", total)

-- ipairs ordering
local arr = { 10, 20, 30 }
for i, v in ipairs(arr) do
  print("ipairs:", i, v)
end

-- higher order
local function map_fn(f, list)
  local r = {}
  for i, v in ipairs(list) do
    r[i] = f(v)
  end
  return r
end
local doubled = map_fn(function(x) return x * 2 end, {1, 2, 3})
print("mapped:", doubled[1], doubled[2], doubled[3])
