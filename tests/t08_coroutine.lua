-- coroutines via the C# bridge (thread-based)
local co = coroutine.create(function(a, b)
  print("start:", a, b)
  local c = coroutine.yield(a + b)
  print("resumed with:", c)
  local d = coroutine.yield(c * 2)
  print("resumed with:", d)
  return "done", d + 1
end)

print("status:", coroutine.status(co))
print("resume1:", coroutine.resume(co, 3, 4))
print("status:", coroutine.status(co))
print("resume2:", coroutine.resume(co, 10))
print("resume3:", coroutine.resume(co, 100))
print("status:", coroutine.status(co))
print("resume4:", coroutine.resume(co))   -- dead

-- type
print("type:", type(co))

-- wrap
local gen = coroutine.wrap(function()
  for i = 1, 3 do coroutine.yield(i * i) end
end)
print("wrap:", gen(), gen(), gen())

-- error propagation through resume
local bad = coroutine.create(function() error("boom") end)
print("err:", coroutine.resume(bad))

-- producer/consumer with yield deep in a call
local function producer()
  for i = 1, 3 do
    coroutine.yield("item" .. i)
  end
end
for v in coroutine.wrap(producer) do
  print("consume:", v)
end
print("OK")
