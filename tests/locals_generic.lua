-- Transpiler-generic port of locals.lua's load-based sections. The original uses
-- load(string.format(...)) to build and run each snippet in the interpreter; here
-- the equivalent code is compiled DIRECTLY so it exercises OUR runtime.
print("testing locals/arithmetic [transpiler-generic]")

-- ---- "testing limits for special instructions" (locals.lua) ----
-- original ran arithmetic with large constants (up to ~2^31) via load; run it
-- directly here so our arithmetic codegen is exercised with the same values.
do
  local p = 4
  for i = 2, 31 do
    for j = -3, 3 do
      local a = j; a = a + (p - j); assert(a == 2 ^ i)
      local b = -j; b = b - (p - j); assert(b == -2 ^ i)
      local c, d = 0, -j; c = d - (p - j); assert(c == -2 ^ i)
    end
    p = 2 * p
  end
end

-- ---- local scoping / shadowing (compiled directly) ----
do
  local a, b = 1, 2
  do
    local a = 10           -- shadow outer a
    assert(a == 10 and b == 2)
    local b = a + 1
    assert(b == 11)
  end
  assert(a == 1 and b == 2)   -- inner locals gone
end

-- many locals in one scope, then read them back
do
  local t = {}
  local a1, a2, a3, a4, a5, a6, a7, a8 = 1, 2, 3, 4, 5, 6, 7, 8
  assert(a1 + a2 + a3 + a4 + a5 + a6 + a7 + a8 == 36)
  a1, a8 = a8, a1              -- multiple assignment / swap
  assert(a1 == 8 and a8 == 1)
end

-- local functions capturing locals as upvalues
do
  local function counter()
    local n = 0
    return function() n = n + 1; return n end
  end
  local c = counter()
  assert(c() == 1 and c() == 2 and c() == 3)
  local c2 = counter()
  assert(c2() == 1)             -- independent upvalue
end

-- 'repeat' scope: locals visible in the until condition
do
  local i = 0
  repeat
    local step = 1
    i = i + step
  until i >= step and i == 3    -- 'step' visible here
  assert(i == 3)
end

print("OK")
