-- standard library: math, string, table, io
print("floor/ceil:", math.floor(3.7), math.ceil(3.2))
print("abs/sqrt:", math.abs(-5), math.sqrt(144))
print("max/min:", math.max(3, 9, 2, 7), math.min(3, 9, 2, 7))
print("pi:", math.floor(math.pi * 100))

print("len:", string.len("hello"))
print("sub:", string.sub("hello world", 1, 5), string.sub("hello world", 7))
print("sub neg:", string.sub("hello", -3))
print("upper/lower:", string.upper("Hi"), string.lower("Hi"))
print("rep:", string.rep("ab", 3))
print("byte/char:", string.byte("A"), string.char(72, 73))
print("format:", string.format("%s=%d (%x) %f", "n", 255, 255, 3.5))

local t = { 1, 2, 3 }
table.insert(t, 4)
table.insert(t, 1, 0)
print("after insert:", t[1], t[2], t[5], "#=" .. #t)
local removed = table.remove(t)
print("removed:", removed, "#=" .. #t)
table.remove(t, 1)
print("after remove front:", t[1], "#=" .. #t)
print("concat:", table.concat({ "a", "b", "c" }, "-"))

io.write("io.write ")
io.write("no", "newline")
io.write("\n")

-- a small real program: bubble sort
local function bubble(a)
  local n = #a
  for i = 1, n do
    for j = 1, n - i do
      if a[j] > a[j + 1] then
        a[j], a[j + 1] = a[j + 1], a[j]
      end
    end
  end
  return a
end
local sorted = bubble({ 5, 2, 8, 1, 9, 3 })
print("sorted:", table.concat(sorted, ","))
