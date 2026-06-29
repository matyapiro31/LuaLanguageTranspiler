-- basic arithmetic, strings, control flow, tables
local x = 1 + 2 * 3
print("x =", x)
print("concat:", "hello" .. " " .. "world", 1 .. 2)

local a, b = 10, 20
a, b = b, a
print("swap:", a, b)

if x > 5 then
  print("x is big")
elseif x == 0 then
  print("zero")
else
  print("small")
end

local sum = 0
for i = 1, 5 do
  sum = sum + i
end
print("sum 1..5 =", sum)

local n = 3
local fact = 1
while n > 0 do
  fact = fact * n
  n = n - 1
end
print("3! =", fact)

local i = 0
repeat
  i = i + 1
until i >= 3
print("repeat i =", i)

local t = { 10, 20, 30, name = "tbl" }
print("t[1], t[3], t.name =", t[1], t[3], t.name)
t[4] = 40
print("len t =", #t)
print("type:", type(t), type(1), type("s"), type(nil), type(print))
print("tostring:", tostring(123), tostring(1.5), tostring(true), tostring(nil))
print("compare:", 1 < 2, 2 <= 2, 3 > 4, "a" < "b")
print("logic:", true and "yes", false or "fallback", not nil)
print("mod/pow/idiv:", 7 % 3, 2 ^ 10, 7 // 2)
