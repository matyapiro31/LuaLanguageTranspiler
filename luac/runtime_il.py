"""Lua runtime support, emitted directly as IL text.

All Lua values are represented as .NET `object`:
  nil      -> null
  boolean  -> boxed System.Boolean
  number   -> boxed System.Double
  string   -> System.String
  table    -> Lua.Table   (defined here)
  function -> Lua.Closure (defined here)

The helpers live in a static class `Lua.RT`. Everything is emitted into the
same module as the compiled program so the resulting .exe is self-contained.
"""

# Shorthand assembly/type references used throughout the emitted IL.
CORE = "[System.Runtime]"

RUNTIME_IL = r"""
// ===================== Lua runtime support =====================

.class public auto ansi beforefieldinit Lua.Table
       extends [System.Runtime]System.Object
{
  // Hash part: object -> object. `keys` records insertion order for pairs();
  // `keyIndex` maps a key to its slot in `keys` so next() is O(1), not O(n)
  // (a linear IndexOf made a full pairs() traversal O(n^2)).
  .field public class [System.Collections]System.Collections.Generic.Dictionary`2<object,object> hash
  .field public class [System.Collections]System.Collections.Generic.List`1<object> keys
  .field public class [System.Collections]System.Collections.Generic.Dictionary`2<object,int32> keyIndex
  .field public class Lua.Table meta

  .method public hidebysig specialname rtspecialname instance void .ctor() cil managed
  {
    .maxstack 8
    ldarg.0
    call instance void [System.Runtime]System.Object::.ctor()
    ldarg.0
    newobj instance void class [System.Collections]System.Collections.Generic.Dictionary`2<object,object>::.ctor()
    stfld class [System.Collections]System.Collections.Generic.Dictionary`2<object,object> Lua.Table::hash
    ldarg.0
    newobj instance void class [System.Collections]System.Collections.Generic.List`1<object>::.ctor()
    stfld class [System.Collections]System.Collections.Generic.List`1<object> Lua.Table::keys
    ldarg.0
    newobj instance void class [System.Collections]System.Collections.Generic.Dictionary`2<object,int32>::.ctor()
    stfld class [System.Collections]System.Collections.Generic.Dictionary`2<object,int32> Lua.Table::keyIndex
    ret
  }

  // canonicalize a key: -0.0 and +0.0 must be the same table key
  .method public hidebysig static object NK(object k) cil managed
  { .maxstack 8
    ldarg.0 isinst [System.Runtime]System.Double brfalse.s same
    ldarg.0 unbox.any [System.Runtime]System.Double ldc.r8 0.0 bne.un.s same
    ldc.r8 0.0 box [System.Runtime]System.Double ret
  same:
    ldarg.0 ret }

  .method public hidebysig instance object Get(object key) cil managed
  {
    .maxstack 8
    .locals init (object v)
    ldarg.1 brtrue.s haveKey
    ldnull ret
  haveKey:
    ldarg.0
    ldfld class [System.Collections]System.Collections.Generic.Dictionary`2<object,object> Lua.Table::hash
    ldarg.1 call object Lua.Table::NK(object)
    ldloca.s v
    callvirt instance bool class [System.Collections]System.Collections.Generic.Dictionary`2<object,object>::TryGetValue(!0, !1&)
    brtrue.s found
    ldnull
    ret
  found:
    ldloc.0
    ret
  }

  .method public hidebysig instance void Set(object key, object val) cil managed
  {
    .maxstack 8
    .locals init (object nk)
    ldarg.1
    brtrue.s ok
    ldstr "table index is nil"
    newobj instance void Lua.LuaError::.ctor(object)
    throw
  ok:
    ldarg.1 isinst [System.Runtime]System.Double brfalse.s notnan
    ldarg.1 unbox.any [System.Runtime]System.Double call bool [System.Runtime]System.Double::IsNaN(float64) brfalse.s notnan
    ldstr "table index is NaN" newobj instance void Lua.LuaError::.ctor(object) throw
  notnan:
    ldarg.1 call object Lua.Table::NK(object) stloc.0
    // val == nil -> remove key
    ldarg.2
    brtrue.s store
    ldarg.0
    ldfld class [System.Collections]System.Collections.Generic.Dictionary`2<object,object> Lua.Table::hash
    ldloc.0
    callvirt instance bool class [System.Collections]System.Collections.Generic.Dictionary`2<object,object>::Remove(!0)
    pop
    ret
  store:
    // record first-seen keys in `keys` + `keyIndex` (guarding against a key that
    // was set to nil then re-added, which must not create a duplicate slot).
    ldarg.0
    ldfld class [System.Collections]System.Collections.Generic.Dictionary`2<object,int32> Lua.Table::keyIndex
    ldloc.0
    callvirt instance bool class [System.Collections]System.Collections.Generic.Dictionary`2<object,int32>::ContainsKey(!0)
    brtrue.s skipKey
    ldarg.0
    ldfld class [System.Collections]System.Collections.Generic.Dictionary`2<object,int32> Lua.Table::keyIndex
    ldloc.0
    ldarg.0 ldfld class [System.Collections]System.Collections.Generic.List`1<object> Lua.Table::keys
    callvirt instance int32 class [System.Collections]System.Collections.Generic.List`1<object>::get_Count()
    callvirt instance void class [System.Collections]System.Collections.Generic.Dictionary`2<object,int32>::set_Item(!0, !1)
    ldarg.0
    ldfld class [System.Collections]System.Collections.Generic.List`1<object> Lua.Table::keys
    ldloc.0
    callvirt instance void class [System.Collections]System.Collections.Generic.List`1<object>::Add(!0)
  skipKey:
    ldarg.0
    ldfld class [System.Collections]System.Collections.Generic.Dictionary`2<object,object> Lua.Table::hash
    ldloc.0
    ldarg.2
    callvirt instance void class [System.Collections]System.Collections.Generic.Dictionary`2<object,object>::set_Item(!0, !1)
    ret
  }

  // Stateless iteration: return {nextKey, nextValue} after 'key' (nil -> first), or {nil}.
  // Scans the insertion-ordered `keys` list, skipping entries since removed.
  .method public hidebysig instance object[] Next(object key) cil managed
  {
    .maxstack 8
    .locals init (class [System.Collections]System.Collections.Generic.List`1<object> ks,
                  int32 i, int32 n, object k, object v, object[] r)
    ldarg.0 ldfld class [System.Collections]System.Collections.Generic.List`1<object> Lua.Table::keys stloc.0
    ldloc.0 callvirt instance int32 class [System.Collections]System.Collections.Generic.List`1<object>::get_Count() stloc.2
    ldarg.1 brtrue.s haveKey
    ldc.i4.0 stloc.1          // start at index 0
    br.s loop
  haveKey:
    // O(1) position lookup; fall back to IndexOf only for an unknown key
    ldarg.0 ldfld class [System.Collections]System.Collections.Generic.Dictionary`2<object,int32> Lua.Table::keyIndex
    ldarg.1 ldloca.s 1
    callvirt instance bool class [System.Collections]System.Collections.Generic.Dictionary`2<object,int32>::TryGetValue(!0, !1&)
    brtrue.s foundIdx
    ldloc.0 ldarg.1 callvirt instance int32 class [System.Collections]System.Collections.Generic.List`1<object>::IndexOf(!0) stloc.1
  foundIdx:
    ldloc.1 ldc.i4.1 add stloc.1      // start after found key
  loop:
    ldloc.1 ldloc.2 bge.s nomore
    ldloc.0 ldloc.1 callvirt instance !0 class [System.Collections]System.Collections.Generic.List`1<object>::get_Item(int32) stloc.3
    ldarg.0 ldloc.3 callvirt instance object Lua.Table::Get(object) stloc.s 4
    ldloc.s 4 brtrue.s emit     // still present -> yield it
    ldloc.1 ldc.i4.1 add stloc.1
    br.s loop
  emit:
    ldc.i4.2 newarr [System.Runtime]System.Object stloc.s 5
    ldloc.s 5 ldc.i4.0 ldloc.3 stelem.ref
    ldloc.s 5 ldc.i4.1 ldloc.s 4 stelem.ref
    ldloc.s 5 ret
  nomore:
    ldc.i4.1 newarr [System.Runtime]System.Object ret
  }
}

// A mutable variable cell; locals captured by closures are shared via these.
.class public auto ansi beforefieldinit Lua.Cell
       extends [System.Runtime]System.Object
{
  .field public object v
  .method public hidebysig specialname rtspecialname instance void .ctor(object iv) cil managed
  {
    .maxstack 8
    ldarg.0 call instance void [System.Runtime]System.Object::.ctor()
    ldarg.0 ldarg.1 stfld object Lua.Cell::v
    ret
  }
}

// A Lua error carries an arbitrary value (not just a string message).
.class public auto ansi beforefieldinit Lua.LuaError
       extends [System.Runtime]System.Exception
{
  .field public object errval
  .method public hidebysig specialname rtspecialname instance void .ctor(object v) cil managed
  {
    .maxstack 8
    ldarg.0 ldarg.1 call string Lua.RT::ToStr(object)
    call instance void [System.Runtime]System.Exception::.ctor(string)
    ldarg.0 ldarg.1 stfld object Lua.LuaError::errval
    ret
  }
}

// IComparer adapter for table.sort; .NET's sort detects inconsistent comparers.
.class public auto ansi beforefieldinit Lua.Cmp
       extends [System.Runtime]System.Object
       implements class [System.Runtime]System.Collections.Generic.IComparer`1<object>
{
  .field public object comp
  .method public hidebysig specialname rtspecialname instance void .ctor(object c) cil managed
  {
    .maxstack 8
    ldarg.0 call instance void [System.Runtime]System.Object::.ctor()
    ldarg.0 ldarg.1 stfld object Lua.Cmp::comp
    ret
  }
  .method public hidebysig newslot virtual final instance int32 Compare(object x, object y) cil managed
  {
    .maxstack 8
    ldarg.0 ldfld object Lua.Cmp::comp brtrue.s usecomp
    // default order
    ldarg.1 ldarg.2 call object Lua.RT::Lt(object, object) call bool Lua.RT::Truthy(object) brtrue.s less
    ldarg.2 ldarg.1 call object Lua.RT::Lt(object, object) call bool Lua.RT::Truthy(object) brtrue.s greater
    ldc.i4.0 ret
  usecomp:
    ldarg.0 ldfld object Lua.Cmp::comp ldarg.1 ldarg.2 call object[] Lua.RT::Pair(object, object) call object[] Lua.RT::Call(object, object[]) call object Lua.RT::First(object[]) call bool Lua.RT::Truthy(object) brtrue.s less
    ldarg.0 ldfld object Lua.Cmp::comp ldarg.2 ldarg.1 call object[] Lua.RT::Pair(object, object) call object[] Lua.RT::Call(object, object[]) call object Lua.RT::First(object[]) call bool Lua.RT::Truthy(object) brtrue.s greater
    ldc.i4.0 ret
  less:
    ldc.i4.m1 ret
  greater:
    ldc.i4.1 ret
  }
}

// Delegate for all Lua functions: (upvalue-cells, args) -> results.
.class public auto ansi sealed Lua.Func
       extends [System.Runtime]System.MulticastDelegate
{
  .method public hidebysig specialname rtspecialname instance void
          .ctor(object 'object', native int 'method') runtime managed { }
  .method public hidebysig virtual instance object[]
          Invoke(object[] upvals, object[] args) runtime managed { }
}

.class public auto ansi beforefieldinit Lua.Closure
       extends [System.Runtime]System.Object
{
  .field public class Lua.Func fn
  .field public object[] ups
  .field public bool builtin       // true for C-side builtins (can't string.dump)
  .field public object[] upnames   // upvalue names (for debug.getupvalue), or null
  .method public hidebysig specialname rtspecialname instance void .ctor(class Lua.Func f, object[] u) cil managed
  {
    .maxstack 8
    ldarg.0
    call instance void [System.Runtime]System.Object::.ctor()
    ldarg.0 ldarg.1 stfld class Lua.Func Lua.Closure::fn
    ldarg.0 ldarg.2 stfld object[] Lua.Closure::ups
    ret
  }
}

.class public abstract auto ansi sealed beforefieldinit Lua.RT
       extends [System.Runtime]System.Object
{
  .field public static initonly object[] EMPTY
  .field public static class Lua.Table G
  .field public static class Lua.Table StringLib
  .field public static class [System.Runtime]System.Random RNG
  .field public static object IPIter
  .field public static object NextIterC
  .field public static class Lua.Table TypeMeta

  .method private hidebysig specialname rtspecialname static void .cctor() cil managed
  {
    .maxstack 8
    ldc.i4.0
    newarr [System.Runtime]System.Object
    stsfld object[] Lua.RT::EMPTY
    newobj instance void Lua.Table::.ctor()
    stsfld class Lua.Table Lua.RT::G
    newobj instance void [System.Runtime]System.Random::.ctor()
    stsfld class [System.Runtime]System.Random Lua.RT::RNG
    ldftn object[] Lua.RT::IpairsIter(object[], object[]) call object Lua.RT::MkBuiltin(native int) stsfld object Lua.RT::IPIter
    ldftn object[] Lua.RT::NextIter(object[], object[]) call object Lua.RT::MkBuiltin(native int) stsfld object Lua.RT::NextIterC
    newobj instance void Lua.Table::.ctor() stsfld class Lua.Table Lua.RT::TypeMeta
    // register builtins
    ldstr "print"     ldftn object[] Lua.RT::Print(object[], object[])      call void Lua.RT::Reg(string, native int)
    ldstr "tostring"  ldftn object[] Lua.RT::B_tostring(object[], object[]) call void Lua.RT::Reg(string, native int)
    ldstr "type"      ldftn object[] Lua.RT::B_type(object[], object[])     call void Lua.RT::Reg(string, native int)
    ldstr "tonumber"  ldftn object[] Lua.RT::B_tonumber(object[], object[]) call void Lua.RT::Reg(string, native int)
    ldstr "error"     ldftn object[] Lua.RT::B_error(object[], object[])    call void Lua.RT::Reg(string, native int)
    ldstr "assert"    ldftn object[] Lua.RT::B_assert(object[], object[])   call void Lua.RT::Reg(string, native int)
    ldstr "pcall"     ldftn object[] Lua.RT::B_pcall(object[], object[])    call void Lua.RT::Reg(string, native int)
    ldstr "xpcall"    ldftn object[] Lua.RT::B_xpcall(object[], object[])   call void Lua.RT::Reg(string, native int)
    ldstr "pairs"     ldftn object[] Lua.RT::B_pairs(object[], object[])    call void Lua.RT::Reg(string, native int)
    ldstr "ipairs"    ldftn object[] Lua.RT::B_ipairs(object[], object[])   call void Lua.RT::Reg(string, native int)
    ldstr "next"      ldftn object[] Lua.RT::NextIter(object[], object[])   call void Lua.RT::Reg(string, native int)
    ldstr "select"    ldftn object[] Lua.RT::B_select(object[], object[])   call void Lua.RT::Reg(string, native int)
    ldstr "collectgarbage" ldftn object[] Lua.RT::B_collectgarbage(object[], object[]) call void Lua.RT::Reg(string, native int)
    ldstr "rawget"    ldftn object[] Lua.RT::B_rawget(object[], object[])   call void Lua.RT::Reg(string, native int)
    ldstr "rawset"    ldftn object[] Lua.RT::B_rawset(object[], object[])   call void Lua.RT::Reg(string, native int)
    ldstr "rawequal"  ldftn object[] Lua.RT::B_rawequal(object[], object[]) call void Lua.RT::Reg(string, native int)
    ldstr "rawlen"    ldftn object[] Lua.RT::B_rawlen(object[], object[])   call void Lua.RT::Reg(string, native int)
    ldstr "unpack"    ldftn object[] Lua.RT::B_unpack(object[], object[])   call void Lua.RT::Reg(string, native int)
    ldstr "setmetatable" ldftn object[] Lua.RT::B_setmetatable(object[], object[]) call void Lua.RT::Reg(string, native int)
    ldstr "getmetatable" ldftn object[] Lua.RT::B_getmetatable(object[], object[]) call void Lua.RT::Reg(string, native int)
    ldstr "require"   ldftn object[] Lua.RT::B_require(object[], object[])  call void Lua.RT::Reg(string, native int)
    ldstr "moduleinfo" ldftn object[] Lua.RT::B_moduleinfo(object[], object[]) call void Lua.RT::Reg(string, native int)
    ldstr "load"      ldftn object[] Lua.RT::B_load(object[], object[])     call void Lua.RT::Reg(string, native int)
    ldstr "loadstring" ldftn object[] Lua.RT::B_load(object[], object[])    call void Lua.RT::Reg(string, native int)
    ldstr "dofile"    ldftn object[] Lua.RT::B_dofile(object[], object[])   call void Lua.RT::Reg(string, native int)
    ldstr "loadfile"  ldftn object[] Lua.RT::B_loadfile(object[], object[]) call void Lua.RT::Reg(string, native int)
    call void Lua.RT::InitLibs()
    // wire the load() bridge: hand the host dispatcher + global table to the C# engine
    ldsfld class Lua.Table Lua.RT::G
    ldnull ldftn object[] Lua.RT::HostDispatch(int32, object[]) newobj instance void [luabridge]LuaBridge.HostFn::.ctor(object, native int)
    call void [luabridge]LuaBridge.Engine::Init(object, class [luabridge]LuaBridge.HostFn)
    // string type metatable: { __index = string }
    ldsfld class Lua.Table Lua.RT::TypeMeta ldstr "string"
    newobj instance void Lua.Table::.ctor() dup ldstr "__index" ldsfld class Lua.Table Lua.RT::StringLib callvirt instance void Lua.Table::Set(object, object)
    callvirt instance void Lua.Table::Set(object, object)
    // _G self-reference and _VERSION
    ldsfld class Lua.Table Lua.RT::G ldstr "_G" ldsfld class Lua.Table Lua.RT::G callvirt instance void Lua.Table::Set(object, object)
    ldsfld class Lua.Table Lua.RT::G ldstr "_VERSION" ldstr "Lua 5.4" callvirt instance void Lua.Table::Set(object, object)
    // arg = command-line arguments table (arg[0]=exe, arg[1..n]=passed args)
    call void Lua.RT::SetupArg()
    // _noposix: this host is not POSIX (Windows / transpiler) -> test suites that
    // gate shell/signal-specific cases on `not _noposix` skip them honestly.
    ldsfld class Lua.Table Lua.RT::G ldstr "_noposix" ldc.i4.1 box [System.Runtime]System.Boolean callvirt instance void Lua.Table::Set(object, object)
    ret
  }

  // Build the global `arg` table from the real process command line.
  .method public hidebysig static void SetupArg() cil managed
  { .maxstack 8
    .locals init (class Lua.Table t, string[] av, int32 i, int32 n)
    newobj instance void Lua.Table::.ctor() stloc.0
    call string[] [System.Runtime]System.Environment::GetCommandLineArgs() stloc.1
    ldloc.1 ldlen conv.i4 stloc.3
    ldc.i4.0 stloc.2
  loop:
    ldloc.2 ldloc.3 bge.s done
    ldloc.0
    ldloc.2 conv.r8 box [System.Runtime]System.Double
    ldloc.1 ldloc.2 ldelem.ref
    callvirt instance void Lua.Table::Set(object, object)
    ldloc.2 ldc.i4.1 add stloc.2 br.s loop
  done:
    ldsfld class Lua.Table Lua.RT::G ldstr "arg" ldloc.0 callvirt instance void Lua.Table::Set(object, object)
    ret }

  .method public hidebysig static void InitLibs() cil managed
  {
    .maxstack 8
    .locals init (class Lua.Table m, class Lua.Table s, class Lua.Table t, class Lua.Table io,
                  class Lua.Table os, class Lua.Table dbg, class Lua.Table bit, class Lua.Table co,
                  class Lua.Table fm, class Lua.Table umeta, class Lua.Table u8,
                  class Lua.Table pkg, class Lua.Table pload)
    // ---- math ----
    ldstr "math" call class Lua.Table Lua.RT::NewLib(string) stloc.0
    ldloc.0 ldstr "floor"  ldftn object[] Lua.RT::M_floor(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "ceil"   ldftn object[] Lua.RT::M_ceil(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "abs"    ldftn object[] Lua.RT::M_abs(object[], object[])   call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "sqrt"   ldftn object[] Lua.RT::M_sqrt(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "sin"    ldftn object[] Lua.RT::M_sin(object[], object[])   call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "cos"    ldftn object[] Lua.RT::M_cos(object[], object[])   call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "max"    ldftn object[] Lua.RT::M_max(object[], object[])   call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "min"    ldftn object[] Lua.RT::M_min(object[], object[])   call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "fmod"   ldftn object[] Lua.RT::M_fmod(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "modf"   ldftn object[] Lua.RT::M_modf(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "log"    ldftn object[] Lua.RT::M_log(object[], object[])   call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "exp"    ldftn object[] Lua.RT::M_exp(object[], object[])   call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "tan"    ldftn object[] Lua.RT::M_tan(object[], object[])   call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "atan"   ldftn object[] Lua.RT::M_atan(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "atan2"  ldftn object[] Lua.RT::M_atan2(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "asin"   ldftn object[] Lua.RT::M_asin(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "acos"   ldftn object[] Lua.RT::M_acos(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "deg"    ldftn object[] Lua.RT::M_deg(object[], object[])   call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "rad"    ldftn object[] Lua.RT::M_rad(object[], object[])   call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "pow"    ldftn object[] Lua.RT::M_pow(object[], object[])   call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "sinh"   ldftn object[] Lua.RT::M_sinh(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "cosh"   ldftn object[] Lua.RT::M_cosh(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "tanh"   ldftn object[] Lua.RT::M_tanh(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "ldexp"  ldftn object[] Lua.RT::M_ldexp(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "frexp"  ldftn object[] Lua.RT::M_frexp(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "type"   ldftn object[] Lua.RT::M_type(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "tointeger" ldftn object[] Lua.RT::M_tointeger(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "random" ldftn object[] Lua.RT::M_random(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "randomseed" ldftn object[] Lua.RT::M_randomseed(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.0 ldstr "pi"     ldc.r8 3.1415926535897931 box [System.Runtime]System.Double callvirt instance void Lua.Table::Set(object, object)
    ldloc.0 ldstr "huge"   ldc.r8 (00 00 00 00 00 00 F0 7F) box [System.Runtime]System.Double callvirt instance void Lua.Table::Set(object, object)
    ldloc.0 ldstr "maxinteger" ldc.r8 9.2233720368547758e18 box [System.Runtime]System.Double callvirt instance void Lua.Table::Set(object, object)
    ldloc.0 ldstr "mininteger" ldc.r8 -9.2233720368547758e18 box [System.Runtime]System.Double callvirt instance void Lua.Table::Set(object, object)
    // ---- string ----
    ldstr "string" call class Lua.Table Lua.RT::NewLib(string) stloc.1
    ldloc.1 stsfld class Lua.Table Lua.RT::StringLib
    ldloc.1 ldstr "len"    ldftn object[] Lua.RT::S_len(object[], object[])    call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.1 ldstr "sub"    ldftn object[] Lua.RT::S_sub(object[], object[])    call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.1 ldstr "upper"  ldftn object[] Lua.RT::S_upper(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.1 ldstr "lower"  ldftn object[] Lua.RT::S_lower(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.1 ldstr "rep"    ldftn object[] Lua.RT::S_rep(object[], object[])    call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.1 ldstr "format" ldftn object[] Lua.RT::Sx_format(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.1 ldstr "dump"   ldftn object[] Lua.RT::B_dump(object[], object[])    call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.1 ldstr "byte"   ldftn object[] Lua.RT::S_byte(object[], object[])   call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.1 ldstr "char"   ldftn object[] Lua.RT::S_char(object[], object[])   call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.1 ldstr "reverse" ldftn object[] Lua.RT::S_reverse(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.1 ldstr "find"   ldftn object[] Lua.RT::Sx_find(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.1 ldstr "match"  ldftn object[] Lua.RT::Sx_match(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.1 ldstr "gmatch" ldftn object[] Lua.RT::Sx_gmatch(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.1 ldstr "gsub"   ldftn object[] Lua.RT::Sx_gsub(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    // ---- table ----
    ldstr "table" call class Lua.Table Lua.RT::NewLib(string) stloc.2
    ldloc.2 ldstr "insert" ldftn object[] Lua.RT::T_insert(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.2 ldstr "remove" ldftn object[] Lua.RT::T_remove(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.2 ldstr "concat" ldftn object[] Lua.RT::T_concat(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.2 ldstr "unpack" ldftn object[] Lua.RT::B_unpack(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.2 ldstr "pack"   ldftn object[] Lua.RT::T_pack(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.2 ldstr "sort"   ldftn object[] Lua.RT::T_sort(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    // ---- io ----
    ldstr "io" call class Lua.Table Lua.RT::NewLib(string) stloc.3
    ldloc.3 ldstr "open"   ldftn object[] Lua.RT::IO_open(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.3 ldstr "write"  ldftn object[] Lua.RT::IO_write(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.3 ldstr "read"   ldftn object[] Lua.RT::IO_read(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.3 ldstr "close"  ldftn object[] Lua.RT::IO_close(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.3 ldstr "output" ldftn object[] Lua.RT::IO_output(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.3 ldstr "input"  ldftn object[] Lua.RT::IO_input(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.3 ldstr "lines"  ldftn object[] Lua.RT::IO_lines(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.3 ldstr "type"   ldftn object[] Lua.RT::IO_type(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.3 ldstr "flush"  ldftn object[] Lua.RT::IO_flush(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.3 ldstr "tmpfile" ldftn object[] Lua.RT::IO_tmpfile(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.3 ldstr "popen"  ldftn object[] Lua.RT::IO_popen(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    // io.stdout / io.stdin / io.stderr handles (LuaFile values from the bridge)
    ldloc.3 ldstr "stdout" call object [luabridge]LuaBridge.Engine::IoStdout() callvirt instance void Lua.Table::Set(object, object)
    ldloc.3 ldstr "stdin"  call object [luabridge]LuaBridge.Engine::IoStdin()  callvirt instance void Lua.Table::Set(object, object)
    ldloc.3 ldstr "stderr" call object [luabridge]LuaBridge.Engine::IoStderr() callvirt instance void Lua.Table::Set(object, object)
    // ---- file-handle methods table (reached via TypeMeta["userdata"].__index) ----
    newobj instance void Lua.Table::.ctor() stloc.s 8
    ldloc.s 8 ldstr "write" ldftn object[] Lua.RT::F_write(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 8 ldstr "read"  ldftn object[] Lua.RT::F_read(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 8 ldstr "close" ldftn object[] Lua.RT::F_close(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 8 ldstr "lines" ldftn object[] Lua.RT::F_lines(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 8 ldstr "flush" ldftn object[] Lua.RT::F_flush(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 8 ldstr "seek"  ldftn object[] Lua.RT::F_seek(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 8 ldstr "setvbuf" ldftn object[] Lua.RT::F_setvbuf(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    // userdata type metatable { __index = file-methods }
    newobj instance void Lua.Table::.ctor() stloc.s 9
    ldloc.s 9 ldstr "__index" ldloc.s 8 callvirt instance void Lua.Table::Set(object, object)
    ldsfld class Lua.Table Lua.RT::TypeMeta ldstr "userdata" ldloc.s 9 callvirt instance void Lua.Table::Set(object, object)
    // ---- os ----
    ldstr "os" call class Lua.Table Lua.RT::NewLib(string) stloc.s 4
    ldloc.s 4 ldstr "time"   ldftn object[] Lua.RT::OS_time(object[], object[])   call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 4 ldstr "clock"  ldftn object[] Lua.RT::OS_clock(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 4 ldstr "date"   ldftn object[] Lua.RT::OS_date(object[], object[])   call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 4 ldstr "getenv" ldftn object[] Lua.RT::OS_getenv(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 4 ldstr "exit"   ldftn object[] Lua.RT::OS_exit(object[], object[])   call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 4 ldstr "execute" ldftn object[] Lua.RT::OS_execute(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 4 ldstr "difftime" ldftn object[] Lua.RT::OS_difftime(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 4 ldstr "tmpname" ldftn object[] Lua.RT::OS_tmpname(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 4 ldstr "remove"  ldftn object[] Lua.RT::OS_remove(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 4 ldstr "rename"  ldftn object[] Lua.RT::OS_rename(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 4 ldstr "setlocale" ldftn object[] Lua.RT::OS_setlocale(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    // ---- utf8 ----
    ldstr "utf8" call class Lua.Table Lua.RT::NewLib(string) stloc.s 10
    ldloc.s 10 ldstr "char"      ldftn object[] Lua.RT::U_char(object[], object[])      call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 10 ldstr "codepoint" ldftn object[] Lua.RT::U_codepoint(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 10 ldstr "len"       ldftn object[] Lua.RT::U_len(object[], object[])       call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 10 ldstr "offset"    ldftn object[] Lua.RT::U_offset(object[], object[])    call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 10 ldstr "codes"     ldftn object[] Lua.RT::U_codes(object[], object[])     call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 10 ldstr "charpattern" call string [luabridge]LuaBridge.Engine::Utf8CharpatternGet() callvirt instance void Lua.Table::Set(object, object)
    // ---- bit32 ----
    ldstr "bit32" call class Lua.Table Lua.RT::NewLib(string) stloc.s 6
    ldloc.s 6 ldstr "band"    ldftn object[] Lua.RT::BT_band(object[], object[])    call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 6 ldstr "bor"     ldftn object[] Lua.RT::BT_bor(object[], object[])     call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 6 ldstr "bxor"    ldftn object[] Lua.RT::BT_bxor(object[], object[])    call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 6 ldstr "bnot"    ldftn object[] Lua.RT::BT_bnot(object[], object[])    call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 6 ldstr "btest"   ldftn object[] Lua.RT::BT_btest(object[], object[])   call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 6 ldstr "lshift"  ldftn object[] Lua.RT::BT_lshift(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 6 ldstr "rshift"  ldftn object[] Lua.RT::BT_rshift(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 6 ldstr "arshift" ldftn object[] Lua.RT::BT_arshift(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 6 ldstr "lrotate" ldftn object[] Lua.RT::BT_lrotate(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 6 ldstr "rrotate" ldftn object[] Lua.RT::BT_rrotate(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 6 ldstr "extract" ldftn object[] Lua.RT::BT_extract(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 6 ldstr "replace" ldftn object[] Lua.RT::BT_replace(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    // ---- coroutine ----
    ldstr "coroutine" call class Lua.Table Lua.RT::NewLib(string) stloc.s 7
    ldloc.s 7 ldstr "create" ldftn object[] Lua.RT::Co_create(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 7 ldstr "resume" ldftn object[] Lua.RT::Co_resume(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 7 ldstr "yield"  ldftn object[] Lua.RT::Co_yield(object[], object[])  call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 7 ldstr "status" ldftn object[] Lua.RT::Co_status(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 7 ldstr "wrap"   ldftn object[] Lua.RT::Co_wrap(object[], object[])   call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 7 ldstr "running" ldftn object[] Lua.RT::Co_running(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 7 ldstr "isyieldable" ldftn object[] Lua.RT::Co_isyieldable(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    // ---- debug (stubs) ----
    ldstr "debug" call class Lua.Table Lua.RT::NewLib(string) stloc.s 5
    ldloc.s 5 ldstr "traceback" ldftn object[] Lua.RT::D_traceback(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 5 ldstr "getinfo"   ldftn object[] Lua.RT::D_getinfo(object[], object[])   call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 5 ldstr "getupvalue" ldftn object[] Lua.RT::D_getupvalue(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 5 ldstr "setupvalue" ldftn object[] Lua.RT::D_setupvalue(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 5 ldstr "sethook"   ldftn object[] Lua.RT::Nop(object[], object[])         call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 5 ldstr "gethook"   ldftn object[] Lua.RT::Nop(object[], object[])         call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 5 ldstr "getlocal"  ldftn object[] Lua.RT::Nop(object[], object[])         call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 5 ldstr "setmetatable" ldftn object[] Lua.RT::D_setmetatable(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 5 ldstr "getmetatable" ldftn object[] Lua.RT::D_getmetatable(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    // ---- package ----
    ldstr "package" call class Lua.Table Lua.RT::NewLib(string) stloc.s 11
    ldloc.s 11 ldstr "path"  ldstr "?.lua;?/init.lua" callvirt instance void Lua.Table::Set(object, object)
    ldloc.s 11 ldstr "cpath" ldstr "?.dll" callvirt instance void Lua.Table::Set(object, object)
    ldloc.s 11 ldstr "config" call string [luabridge]LuaBridge.Engine::PkgConfig() callvirt instance void Lua.Table::Set(object, object)
    ldloc.s 11 ldstr "preload" newobj instance void Lua.Table::.ctor() callvirt instance void Lua.Table::Set(object, object)
    ldloc.s 11 ldstr "searchpath" ldftn object[] Lua.RT::PKG_searchpath(object[], object[]) call void Lua.RT::RegT(class Lua.Table, string, native int)
    ldloc.s 11 ldstr "loadlib"    ldftn object[] Lua.RT::PKG_loadlib(object[], object[])    call void Lua.RT::RegT(class Lua.Table, string, native int)
    // package.loaded, prepopulated with the standard libraries
    newobj instance void Lua.Table::.ctor() stloc.s 12
    ldloc.s 12 ldstr "math"      ldloc.0    callvirt instance void Lua.Table::Set(object, object)
    ldloc.s 12 ldstr "string"    ldloc.1    callvirt instance void Lua.Table::Set(object, object)
    ldloc.s 12 ldstr "table"     ldloc.2    callvirt instance void Lua.Table::Set(object, object)
    ldloc.s 12 ldstr "io"        ldloc.3    callvirt instance void Lua.Table::Set(object, object)
    ldloc.s 12 ldstr "os"        ldloc.s 4  callvirt instance void Lua.Table::Set(object, object)
    ldloc.s 12 ldstr "debug"     ldloc.s 5  callvirt instance void Lua.Table::Set(object, object)
    ldloc.s 12 ldstr "bit32"     ldloc.s 6  callvirt instance void Lua.Table::Set(object, object)
    ldloc.s 12 ldstr "coroutine" ldloc.s 7  callvirt instance void Lua.Table::Set(object, object)
    ldloc.s 12 ldstr "utf8"      ldloc.s 10 callvirt instance void Lua.Table::Set(object, object)
    ldloc.s 12 ldstr "package"   ldloc.s 11 callvirt instance void Lua.Table::Set(object, object)
    ldloc.s 12 ldstr "_G" ldsfld class Lua.Table Lua.RT::G callvirt instance void Lua.Table::Set(object, object)
    ldloc.s 11 ldstr "loaded" ldloc.s 12 callvirt instance void Lua.Table::Set(object, object)
    ret
  }

  // build a builtin closure value from a Func-shaped method pointer
  .method public hidebysig static object MkBuiltin(native int fp) cil managed
  {
    .maxstack 8
    ldnull ldarg.0 newobj instance void Lua.Func::.ctor(object, native int)
    ldsfld object[] Lua.RT::EMPTY
    newobj instance void Lua.Closure::.ctor(class Lua.Func, object[])
    dup ldc.i4.1 stfld bool Lua.Closure::builtin
    ret
  }

  // set table[name] = builtin closure
  .method public hidebysig static void RegT(class Lua.Table t, string name, native int fp) cil managed
  {
    .maxstack 8
    ldarg.0 ldarg.1 ldarg.2 call object Lua.RT::MkBuiltin(native int)
    callvirt instance void Lua.Table::Set(object, object)
    ret
  }

  // create a library table, store it as a global, return it
  .method public hidebysig static class Lua.Table NewLib(string name) cil managed
  {
    .maxstack 8
    .locals init (class Lua.Table t)
    newobj instance void Lua.Table::.ctor() stloc.0
    ldsfld class Lua.Table Lua.RT::G ldarg.0 ldloc.0 callvirt instance void Lua.Table::Set(object, object)
    ldloc.0 ret
  }

  // wrap a static Lua.Func-shaped method pointer into a Closure and store in G
  .method public hidebysig static void Reg(string name, native int fp) cil managed
  {
    .maxstack 8
    ldsfld class Lua.Table Lua.RT::G
    ldarg.0
    ldnull
    ldarg.1
    newobj instance void Lua.Func::.ctor(object, native int)
    ldsfld object[] Lua.RT::EMPTY
    newobj instance void Lua.Closure::.ctor(class Lua.Func, object[])
    dup ldc.i4.1 stfld bool Lua.Closure::builtin
    callvirt instance void Lua.Table::Set(object, object)
    ret
  }

  // read/write globals
  // globals are fields of _ENV (== _G); honor its metatable like real Lua
  .method public hidebysig static object GetGlobal(string name) cil managed
  {
    .maxstack 8
    ldsfld class Lua.Table Lua.RT::G ldarg.0 call object Lua.RT::Index(object, object) ret
  }
  .method public hidebysig static void SetGlobal(string name, object v) cil managed
  {
    .maxstack 8
    ldsfld class Lua.Table Lua.RT::G ldarg.0 ldarg.1 call void Lua.RT::SetIndex(object, object, object) ret
  }

  // ---- truthiness: only nil and false are false ----
  .method public hidebysig static bool Truthy(object v) cil managed
  {
    .maxstack 8
    ldarg.0
    brfalse.s isfalse
    ldarg.0
    isinst [System.Runtime]System.Boolean
    brfalse.s istrue
    ldarg.0
    unbox.any [System.Runtime]System.Boolean
    ret
  isfalse:
    ldc.i4.0
    ret
  istrue:
    ldc.i4.1
    ret
  }

  // ---- coerce to number (double); strings parsed, else throw ----
  // numeric-for control value: a number, or a numeric string (coerced). A
  // non-numeric value raises "'for' <what> must be a number".
  // `what` is "initial value" / "limit" / "step".
  .method public hidebysig static float64 ForNum(object v, string what) cil managed
  { .maxstack 8
    .locals init (float64 d)
    ldarg.0 ldloca.s 0 call bool Lua.RT::TryNum(object, float64&) brfalse.s bad
    ldloc.0 ret
  bad:
    ldstr "'for' " ldarg.1 ldstr " must be a number"
    call string [System.Runtime]System.String::Concat(string, string, string)
    newobj instance void Lua.LuaError::.ctor(object) throw }

  .method public hidebysig static float64 ToNum(object v) cil managed
  {
    .maxstack 8
    ldarg.0
    isinst [System.Runtime]System.Double
    brtrue.s isnum
    ldarg.0
    isinst [System.Runtime]System.String
    brtrue.s isstr
    ldstr "attempt to perform arithmetic on a non-number value"
    newobj instance void [System.Runtime]System.Exception::.ctor(string)
    throw
  isstr:
    ldarg.0 castclass [System.Runtime]System.String
    call object [luabridge]LuaBridge.Engine::Str2Num(string)
    dup brtrue.s gotnum
    pop ldstr "attempt to perform arithmetic on a non-number value"
    newobj instance void Lua.LuaError::.ctor(object) throw
  gotnum:
    unbox.any [System.Runtime]System.Double ret
  isnum:
    ldarg.0
    unbox.any [System.Runtime]System.Double
    ret
  }

  .method public hidebysig static object Box(float64 d) cil managed
  {
    .maxstack 8
    ldarg.0
    box [System.Runtime]System.Double
    ret
  }

  .method public hidebysig static object BoxB(bool b) cil managed
  {
    .maxstack 8
    ldarg.0
    box [System.Runtime]System.Boolean
    ret
  }

  // ---- arithmetic (with metamethod fallback) ----
  // try to read a number (double or numeric string); returns success
  .method public hidebysig static bool TryNum(object v, float64& d) cil managed
  { .maxstack 8
    .locals init (float64 tmp)
    ldarg.0 isinst [System.Runtime]System.Double brfalse.s notd
    ldarg.1 ldarg.0 unbox.any [System.Runtime]System.Double stind.r8
    ldc.i4.1 ret
  notd:
    ldarg.0 isinst [System.Runtime]System.String brfalse.s no
    ldarg.0 castclass [System.Runtime]System.String call object [luabridge]LuaBridge.Engine::Str2Num(string)
    dup brtrue.s okstr
    pop ldc.i4.0 ret
  okstr:
    unbox.any [System.Runtime]System.Double stloc.0
    ldarg.1 ldloc.0 stind.r8 ldc.i4.1 ret
  no:
    ldc.i4.0 ret }

  // binary metamethod dispatch; throws err if neither operand defines it
  // a op b via metamethod `ev`; on failure raise a Lua-style arithmetic error
  // naming the offending (non-number) operand and its source description.
  //   verb: "perform arithmetic on" | "concatenate" ...
  //   da/db: operand descriptions ("global 'x'") or null.
  .method public hidebysig static object MetaBin(object a, object b, string ev, string verb, string da, string db) cil managed
  { .maxstack 8
    .locals init (object h, float64 tmp)
    ldarg.0 ldarg.2 call object Lua.RT::GetMeta(object, string) stloc.0
    ldloc.0 brtrue.s have
    ldarg.1 ldarg.2 call object Lua.RT::GetMeta(object, string) stloc.0
    ldloc.0 brtrue.s have
    // no metamethod: the bad operand is the one that isn't a number
    ldarg.0 ldloca.s 1 call bool Lua.RT::TryNum(object, float64&) brfalse.s badA
    // a is a number -> b is bad
    ldstr "attempt to " ldarg.3 ldstr " a " call string [System.Runtime]System.String::Concat(string, string, string)
    ldarg.1 ldstr " value" ldarg.s 5 call string Lua.RT::ErrMsg(string, object, string, string)
    newobj instance void Lua.LuaError::.ctor(object) throw
  badA:
    ldstr "attempt to " ldarg.3 ldstr " a " call string [System.Runtime]System.String::Concat(string, string, string)
    ldarg.0 ldstr " value" ldarg.s 4 call string Lua.RT::ErrMsg(string, object, string, string)
    newobj instance void Lua.LuaError::.ctor(object) throw
  have:
    ldloc.0 ldarg.0 ldarg.1 call object[] Lua.RT::Pair(object, object)
    call object[] Lua.RT::Call(object, object[]) call object Lua.RT::First(object[]) ret }

  .method public hidebysig static object Add(object a, object b, string descA, string descB) cil managed
  { .maxstack 8
    .locals init (float64 x, float64 y)
    ldarg.0 ldloca.s x call bool Lua.RT::TryNum(object, float64&) brfalse.s meta
    ldarg.1 ldloca.s y call bool Lua.RT::TryNum(object, float64&) brfalse.s meta
    ldloc.0 ldloc.1 add box [System.Runtime]System.Double ret
  meta:
    ldarg.0 ldarg.1 ldstr "__add" ldstr "perform arithmetic on" ldarg.2 ldarg.3 call object Lua.RT::MetaBin(object, object, string, string, string, string) ret }

  .method public hidebysig static object Sub(object a, object b, string descA, string descB) cil managed
  { .maxstack 8
    .locals init (float64 x, float64 y)
    ldarg.0 ldloca.s x call bool Lua.RT::TryNum(object, float64&) brfalse.s meta
    ldarg.1 ldloca.s y call bool Lua.RT::TryNum(object, float64&) brfalse.s meta
    ldloc.0 ldloc.1 sub box [System.Runtime]System.Double ret
  meta:
    ldarg.0 ldarg.1 ldstr "__sub" ldstr "perform arithmetic on" ldarg.2 ldarg.3 call object Lua.RT::MetaBin(object, object, string, string, string, string) ret }

  .method public hidebysig static object Mul(object a, object b, string descA, string descB) cil managed
  { .maxstack 8
    .locals init (float64 x, float64 y)
    ldarg.0 ldloca.s x call bool Lua.RT::TryNum(object, float64&) brfalse.s meta
    ldarg.1 ldloca.s y call bool Lua.RT::TryNum(object, float64&) brfalse.s meta
    ldloc.0 ldloc.1 mul box [System.Runtime]System.Double ret
  meta:
    ldarg.0 ldarg.1 ldstr "__mul" ldstr "perform arithmetic on" ldarg.2 ldarg.3 call object Lua.RT::MetaBin(object, object, string, string, string, string) ret }

  .method public hidebysig static object Div(object a, object b, string descA, string descB) cil managed
  { .maxstack 8
    .locals init (float64 x, float64 y)
    ldarg.0 ldloca.s x call bool Lua.RT::TryNum(object, float64&) brfalse.s meta
    ldarg.1 ldloca.s y call bool Lua.RT::TryNum(object, float64&) brfalse.s meta
    ldloc.0 ldloc.1 div box [System.Runtime]System.Double ret
  meta:
    ldarg.0 ldarg.1 ldstr "__div" ldstr "perform arithmetic on" ldarg.2 ldarg.3 call object Lua.RT::MetaBin(object, object, string, string, string, string) ret }

  .method public hidebysig static object IDiv(object a, object b, string descA, string descB) cil managed
  { .maxstack 8
    .locals init (float64 x, float64 y)
    ldarg.0 ldloca.s x call bool Lua.RT::TryNum(object, float64&) brfalse.s meta
    ldarg.1 ldloca.s y call bool Lua.RT::TryNum(object, float64&) brfalse.s meta
    ldloc.0 ldloc.1 div call float64 [System.Runtime]System.Math::Floor(float64) box [System.Runtime]System.Double ret
  meta:
    ldarg.0 ldarg.1 ldstr "__idiv" ldstr "perform arithmetic on" ldarg.2 ldarg.3 call object Lua.RT::MetaBin(object, object, string, string, string, string) ret }

  // Lua modulo: a - floor(a/b)*b
  .method public hidebysig static object Mod(object a, object b, string descA, string descB) cil managed
  { .maxstack 8
    .locals init (float64 x, float64 y)
    ldarg.0 ldloca.s x call bool Lua.RT::TryNum(object, float64&) brfalse.s meta
    ldarg.1 ldloca.s y call bool Lua.RT::TryNum(object, float64&) brfalse.s meta
    ldloc.0
    ldloc.0 ldloc.1 div call float64 [System.Runtime]System.Math::Floor(float64) ldloc.1 mul
    sub box [System.Runtime]System.Double ret
  meta:
    ldarg.0 ldarg.1 ldstr "__mod" ldstr "perform arithmetic on" ldarg.2 ldarg.3 call object Lua.RT::MetaBin(object, object, string, string, string, string) ret }

  .method public hidebysig static object Pow(object a, object b, string descA, string descB) cil managed
  { .maxstack 8
    .locals init (float64 x, float64 y)
    ldarg.0 ldloca.s x call bool Lua.RT::TryNum(object, float64&) brfalse.s meta
    ldarg.1 ldloca.s y call bool Lua.RT::TryNum(object, float64&) brfalse.s meta
    ldloc.0 ldloc.1 call float64 [System.Runtime]System.Math::Pow(float64, float64) box [System.Runtime]System.Double ret
  meta:
    ldarg.0 ldarg.1 ldstr "__pow" ldstr "perform arithmetic on" ldarg.2 ldarg.3 call object Lua.RT::MetaBin(object, object, string, string, string, string) ret }

  .method public hidebysig static object Neg(object a, string desc) cil managed
  { .maxstack 8
    .locals init (float64 x, object h)
    ldarg.0 ldloca.s x call bool Lua.RT::TryNum(object, float64&) brfalse.s meta
    ldloc.0 neg box [System.Runtime]System.Double ret
  meta:
    ldarg.0 ldstr "__unm" call object Lua.RT::GetMeta(object, string) stloc.1
    ldloc.1 brtrue.s have
    ldstr "attempt to perform arithmetic on a " ldarg.0 ldstr " value" ldarg.1 call string Lua.RT::ErrMsg(string, object, string, string)
    newobj instance void Lua.LuaError::.ctor(object) throw
  have:
    ldloc.1 ldarg.0 ldarg.0 call object[] Lua.RT::Pair(object, object) call object[] Lua.RT::Call(object, object[]) call object Lua.RT::First(object[]) ret }

  .method public hidebysig static object Not(object a) cil managed
  { .maxstack 8
    ldarg.0 call bool Lua.RT::Truthy(object)
    ldc.i4.0 ceq
    box [System.Runtime]System.Boolean ret }

  // ---- length: string length or table border ----
  .method public hidebysig static object Len(object a, string desc) cil managed
  { .maxstack 8
    .locals init (class Lua.Table t, int32 n)
    ldarg.0
    isinst [System.Runtime]System.String
    brfalse.s nottstr
    ldarg.0 castclass [System.Runtime]System.String
    callvirt instance int32 [System.Runtime]System.String::get_Length()
    conv.r8 box [System.Runtime]System.Double ret
  nottstr:
    ldarg.0 isinst Lua.Table
    stloc.0
    ldloc.0
    brtrue.s istab
    ldstr "attempt to get length of a " ldarg.0 ldstr " value" ldarg.1 call string Lua.RT::ErrMsg(string, object, string, string)
    newobj instance void Lua.LuaError::.ctor(object)
    throw
  istab:
    ldarg.0 ldstr "__len" call object Lua.RT::GetMeta(object, string) dup brtrue.s lenMeta
    pop
    ldloc.0 call int32 Lua.RT::Len2(class Lua.Table) conv.r8 box [System.Runtime]System.Double ret
  lenMeta:
    ldarg.0 call object[] Lua.RT::One(object) call object[] Lua.RT::Call(object, object[]) call object Lua.RT::First(object[]) ret }

  // ---- comparisons (return boxed bool) ----
  .method public hidebysig static bool EqRaw(object a, object b) cil managed
  { .maxstack 8
    .locals init (bool ba, bool bb)
    // both null
    ldarg.0 brtrue.s a_notnull
    ldarg.1 ldnull ceq ret
  a_notnull:
    ldarg.1 brtrue.s both_notnull
    ldc.i4.0 ret
  both_notnull:
    // number == number
    ldarg.0 isinst [System.Runtime]System.Double stloc.0
    ldarg.1 isinst [System.Runtime]System.Double stloc.1
    ldloc.0 ldloc.1 and brfalse.s notnum
    ldarg.0 unbox.any [System.Runtime]System.Double
    ldarg.1 unbox.any [System.Runtime]System.Double
    ceq ret
  notnum:
    // fall back to Object.Equals (handles string, bool, reference identity)
    ldarg.0
    ldarg.1
    call bool [System.Runtime]System.Object::Equals(object, object)
    ret }

  // equality with __eq fallback (only when both are tables and not rawequal)
  .method public hidebysig static bool EqVal(object a, object b) cil managed
  { .maxstack 8
    .locals init (object h)
    ldarg.0 ldarg.1 call bool Lua.RT::EqRaw(object, object) brfalse.s tryMeta
    ldc.i4.1 ret
  tryMeta:
    ldarg.0 isinst Lua.Table brfalse.s no
    ldarg.1 isinst Lua.Table brfalse.s no
    ldarg.0 ldstr "__eq" call object Lua.RT::GetMeta(object, string) stloc.0
    ldloc.0 brtrue.s have
    ldarg.1 ldstr "__eq" call object Lua.RT::GetMeta(object, string) stloc.0
    ldloc.0 brfalse.s no
  have:
    ldloc.0 ldarg.0 ldarg.1 call object[] Lua.RT::Pair(object, object)
    call object[] Lua.RT::Call(object, object[]) call object Lua.RT::First(object[])
    call bool Lua.RT::Truthy(object) ret
  no:
    ldc.i4.0 ret }

  .method public hidebysig static object Eq(object a, object b) cil managed
  { .maxstack 8
    ldarg.0 ldarg.1 call bool Lua.RT::EqVal(object,object)
    box [System.Runtime]System.Boolean ret }

  .method public hidebysig static object Ne(object a, object b) cil managed
  { .maxstack 8
    ldarg.0 ldarg.1 call bool Lua.RT::EqVal(object,object)
    ldc.i4.0 ceq box [System.Runtime]System.Boolean ret }

  // compare: -1,0,1 ; throws if not both numbers or both strings
  .method public hidebysig static int32 Cmp(object a, object b) cil managed
  { .maxstack 8
    .locals init (float64 x, float64 y)
    ldarg.0 isinst [System.Runtime]System.String
    ldarg.1 isinst [System.Runtime]System.String
    and brfalse.s nums
    ldarg.0 castclass [System.Runtime]System.String
    ldarg.1 castclass [System.Runtime]System.String
    call int32 [System.Runtime]System.String::CompareOrdinal(string, string)
    ret
  nums:
    ldarg.0 call float64 Lua.RT::ToNum(object) stloc.0
    ldarg.1 call float64 Lua.RT::ToNum(object) stloc.1
    ldloc.0 ldloc.1 blt.s lt
    ldloc.0 ldloc.1 bgt.s gt
    ldc.i4.0 ret
  lt:
    ldc.i4.m1 ret
  gt:
    ldc.i4.1 ret }

  // both operands are numbers, or both strings?
  .method public hidebysig static bool Ordable(object a, object b) cil managed
  { .maxstack 8
    ldarg.0 isinst [System.Runtime]System.Double ldarg.1 isinst [System.Runtime]System.Double and brtrue.s yes
    ldarg.0 isinst [System.Runtime]System.String ldarg.1 isinst [System.Runtime]System.String and brtrue.s yes
    ldc.i4.0 ret
  yes: ldc.i4.1 ret }

  // true if either operand is a NaN number (all NaN comparisons are false)
  .method public hidebysig static bool NumNaN(object a, object b) cil managed
  { .maxstack 8
    ldarg.0 isinst [System.Runtime]System.Double brfalse.s ckb
    ldarg.0 unbox.any [System.Runtime]System.Double call bool [System.Runtime]System.Double::IsNaN(float64) brtrue.s yes
  ckb:
    ldarg.1 isinst [System.Runtime]System.Double brfalse.s no
    ldarg.1 unbox.any [System.Runtime]System.Double call bool [System.Runtime]System.Double::IsNaN(float64) brtrue.s yes
  no: ldc.i4.0 ret
  yes: ldc.i4.1 ret }

  // Lua-style comparison error: "attempt to compare two T values" (same type) or
  // "attempt to compare T1 with T2" (different types).
  .method public hidebysig static string CmpErr(object a, object b) cil managed
  { .maxstack 8
    .locals init (string ta, string tb)
    ldarg.0 call string Lua.RT::TypeName(object) stloc.0
    ldarg.1 call string Lua.RT::TypeName(object) stloc.1
    ldloc.0 ldloc.1 call bool [System.Runtime]System.String::op_Equality(string, string) brfalse.s diff
    ldstr "attempt to compare two " ldloc.0 ldstr " values" call string [System.Runtime]System.String::Concat(string, string, string) ret
  diff:
    ldstr "attempt to compare " ldloc.0 ldstr " with " ldloc.1 call string [System.Runtime]System.String::Concat(string, string, string, string) ret }

  // comparison metamethod ev (__lt/__le); if none, raise CmpErr
  .method public hidebysig static object MetaCmp(object a, object b, string ev) cil managed
  { .maxstack 8
    .locals init (object h)
    ldarg.0 ldarg.2 call object Lua.RT::GetMeta(object, string) stloc.0
    ldloc.0 brtrue.s have
    ldarg.1 ldarg.2 call object Lua.RT::GetMeta(object, string) stloc.0
    ldloc.0 brtrue.s have
    ldarg.0 ldarg.1 call string Lua.RT::CmpErr(object, object) newobj instance void Lua.LuaError::.ctor(object) throw
  have:
    ldloc.0 ldarg.0 ldarg.1 call object[] Lua.RT::Pair(object, object)
    call object[] Lua.RT::Call(object, object[]) call object Lua.RT::First(object[]) ret }

  .method public hidebysig static object Lt(object a, object b) cil managed
  { .maxstack 8
    ldarg.0 ldarg.1 call bool Lua.RT::NumNaN(object, object) brtrue.s nan
    ldarg.0 ldarg.1 call bool Lua.RT::Ordable(object, object) brfalse.s meta
    ldarg.0 ldarg.1 call int32 Lua.RT::Cmp(object,object) ldc.i4.0 clt box [System.Runtime]System.Boolean ret
  nan:
    ldc.i4.0 box [System.Runtime]System.Boolean ret
  meta:
    ldarg.0 ldarg.1 ldstr "__lt" call object Lua.RT::MetaCmp(object, object, string)
    call bool Lua.RT::Truthy(object) box [System.Runtime]System.Boolean ret }

  .method public hidebysig static object Le(object a, object b) cil managed
  { .maxstack 8
    .locals init (object h)
    ldarg.0 ldarg.1 call bool Lua.RT::NumNaN(object, object) brtrue nan
    ldarg.0 ldarg.1 call bool Lua.RT::Ordable(object, object) brfalse.s meta
    ldarg.0 ldarg.1 call int32 Lua.RT::Cmp(object,object) ldc.i4.1 clt box [System.Runtime]System.Boolean ret
  meta:
    ldarg.0 ldstr "__le" call object Lua.RT::GetMeta(object, string) stloc.0
    ldloc.0 brtrue.s useLe
    ldarg.1 ldstr "__le" call object Lua.RT::GetMeta(object, string) stloc.0
    ldloc.0 brtrue.s useLe
    // fallback (Lua 5.3): a <= b  ==  not (b < a)
    ldarg.0 ldstr "__lt" call object Lua.RT::GetMeta(object, string) brtrue.s useLtFb
    ldarg.1 ldstr "__lt" call object Lua.RT::GetMeta(object, string) brtrue.s useLtFb
    ldarg.0 ldarg.1 call string Lua.RT::CmpErr(object, object) newobj instance void Lua.LuaError::.ctor(object) throw
  useLe:
    ldloc.0 ldarg.0 ldarg.1 call object[] Lua.RT::Pair(object, object) call object[] Lua.RT::Call(object, object[]) call object Lua.RT::First(object[])
    call bool Lua.RT::Truthy(object) box [System.Runtime]System.Boolean ret
  useLtFb:
    ldarg.1 ldarg.0 call object Lua.RT::Lt(object, object) call bool Lua.RT::Truthy(object)
    ldc.i4.0 ceq box [System.Runtime]System.Boolean ret
  nan:
    ldc.i4.0 box [System.Runtime]System.Boolean ret }

  // a > b  ==  b < a ;  a >= b  ==  b <= a
  .method public hidebysig static object Gt(object a, object b) cil managed
  { .maxstack 8
    ldarg.1 ldarg.0 call object Lua.RT::Lt(object, object) ret }

  .method public hidebysig static object Ge(object a, object b) cil managed
  { .maxstack 8
    ldarg.1 ldarg.0 call object Lua.RT::Le(object, object) ret }

  // ---- concatenation (with __concat) ----
  .method public hidebysig static bool Concatable(object v) cil managed
  { .maxstack 8
    ldarg.0 isinst [System.Runtime]System.String brtrue.s yes
    ldarg.0 isinst [System.Runtime]System.Double brtrue.s yes
    ldc.i4.0 ret
  yes: ldc.i4.1 ret }

  .method public hidebysig static object Concat(object a, object b, string descA, string descB) cil managed
  { .maxstack 8
    ldarg.0 call bool Lua.RT::Concatable(object) brfalse.s meta
    ldarg.1 call bool Lua.RT::Concatable(object) brfalse.s meta
    ldarg.0 call string Lua.RT::ToStr(object)
    ldarg.1 call string Lua.RT::ToStr(object)
    call string [System.Runtime]System.String::Concat(string, string)
    ret
  meta:
    ldarg.0 ldarg.1 ldarg.2 ldarg.3 call object Lua.RT::MetaConcat(object, object, string, string) ret }

  // __concat metamethod, else a Lua-style "attempt to concatenate a TYPE value
  // (desc)" naming the operand that isn't a string/number.
  .method public hidebysig static object MetaConcat(object a, object b, string da, string db) cil managed
  { .maxstack 8
    .locals init (object h)
    ldarg.0 ldstr "__concat" call object Lua.RT::GetMeta(object, string) stloc.0
    ldloc.0 brtrue.s have
    ldarg.1 ldstr "__concat" call object Lua.RT::GetMeta(object, string) stloc.0
    ldloc.0 brtrue.s have
    ldarg.0 call bool Lua.RT::Concatable(object) brfalse.s badA
    ldstr "attempt to concatenate a " ldarg.1 ldstr " value" ldarg.3 call string Lua.RT::ErrMsg(string, object, string, string)
    newobj instance void Lua.LuaError::.ctor(object) throw
  badA:
    ldstr "attempt to concatenate a " ldarg.0 ldstr " value" ldarg.2 call string Lua.RT::ErrMsg(string, object, string, string)
    newobj instance void Lua.LuaError::.ctor(object) throw
  have:
    ldloc.0 ldarg.0 ldarg.1 call object[] Lua.RT::Pair(object, object)
    call object[] Lua.RT::Call(object, object[]) call object Lua.RT::First(object[]) ret }

  // ---- string conversion (Lua tostring semantics) ----
  .method public hidebysig static string ToStr(object v) cil managed
  {
    .maxstack 8
    .locals init (float64 d, int64 i, int32 h)
    ldarg.0
    brfalse isnil
    ldarg.0 isinst [System.Runtime]System.String brtrue isstr
    ldarg.0 isinst [System.Runtime]System.Boolean brtrue isbool
    ldarg.0 isinst [System.Runtime]System.Double brtrue isnum
    ldarg.0 isinst Lua.Table brtrue istab
    ldarg.0 isinst Lua.Closure brtrue isfun
    ldarg.0 isinst [luabridge]LuaBridge.Coro brtrue isco
    ldarg.0 callvirt instance string [System.Runtime]System.Object::ToString()
    ret
  isco:
    ldstr "thread: 0x"
    ldarg.0 callvirt instance int32 [System.Runtime]System.Object::GetHashCode() stloc.2
    ldloca.s h ldstr "x8" call instance string [System.Runtime]System.Int32::ToString(string)
    call string [System.Runtime]System.String::Concat(string, string)
    ret
  isnil:
    ldstr "nil" ret
  isstr:
    ldarg.0 castclass [System.Runtime]System.String ret
  isbool:
    ldarg.0 unbox.any [System.Runtime]System.Boolean brtrue.s btrue
    ldstr "false" ret
  btrue:
    ldstr "true" ret
  istab:
    ldarg.0 ldstr "__tostring" call object Lua.RT::GetMeta(object, string) dup brtrue.s tsMeta
    pop
    ldarg.0 ldstr "__name" call object Lua.RT::GetMeta(object, string) dup brtrue.s namedTab
    pop
    ldstr "table: 0x"
    ldarg.0 callvirt instance int32 [System.Runtime]System.Object::GetHashCode() stloc.2
    ldloca.s h
    ldstr "x8"
    call instance string [System.Runtime]System.Int32::ToString(string)
    call string [System.Runtime]System.String::Concat(string, string)
    ret
  tsMeta:
    ldarg.0 call object[] Lua.RT::One(object) call object[] Lua.RT::Call(object, object[]) call object Lua.RT::First(object[])
    castclass [System.Runtime]System.String ret
  namedTab:
    call string Lua.RT::ToStr(object)
    ldstr ": 0x" call string [System.Runtime]System.String::Concat(string, string)
    ldarg.0 callvirt instance int32 [System.Runtime]System.Object::GetHashCode() stloc.2
    ldloca.s h ldstr "x8" call instance string [System.Runtime]System.Int32::ToString(string)
    call string [System.Runtime]System.String::Concat(string, string)
    ret
  isfun:
    ldstr "function: 0x"
    ldarg.0 callvirt instance int32 [System.Runtime]System.Object::GetHashCode() stloc.2
    ldloca.s h
    ldstr "x8"
    call instance string [System.Runtime]System.Int32::ToString(string)
    call string [System.Runtime]System.String::Concat(string, string)
    ret
  isnum:
    ldarg.0 unbox.any [System.Runtime]System.Double stloc.0
    // integral and finite -> print as integer
    ldloc.0 call bool [System.Runtime]System.Double::IsInfinity(float64) brtrue.s asg
    ldloc.0 call bool [System.Runtime]System.Double::IsNaN(float64) brtrue.s asg
    ldloc.0 call float64 [System.Runtime]System.Math::Floor(float64)
    ldloc.0 ceq brfalse.s asg
    // within int64 range?
    ldloc.0 ldc.r8 9.2233720368547758e18 clt brfalse.s asg
    ldloc.0 ldc.r8 -9.2233720368547758e18 cgt brfalse.s asg
    ldloc.0 conv.i8 stloc.1
    ldloca.s i
    call class [System.Runtime]System.Globalization.CultureInfo [System.Runtime]System.Globalization.CultureInfo::get_InvariantCulture()
    call instance string [System.Runtime]System.Int64::ToString(class [System.Runtime]System.IFormatProvider)
    ret
  asg:
    ldloca.s d
    ldstr "G14"
    call class [System.Runtime]System.Globalization.CultureInfo [System.Runtime]System.Globalization.CultureInfo::get_InvariantCulture()
    call instance string [System.Runtime]System.Double::ToString(string, class [System.Runtime]System.IFormatProvider)
    ret
  }

  // the metatable of a value (table's own, or its type metatable), or null
  .method public hidebysig static class Lua.Table MetaOf(object v) cil managed
  { .maxstack 8
    .locals init (class Lua.Table t)
    ldarg.0 isinst Lua.Table stloc.0
    ldloc.0 brfalse.s typed
    ldloc.0 ldfld class Lua.Table Lua.Table::meta ret
  typed:
    ldsfld class Lua.Table Lua.RT::TypeMeta ldarg.0 call string Lua.RT::TypeName(object)
    callvirt instance object Lua.Table::Get(object) isinst Lua.Table ret }

  // fetch metamethod 'name' for value v, or null
  .method public hidebysig static object GetMeta(object v, string name) cil managed
  { .maxstack 8
    .locals init (class Lua.Table mt)
    ldarg.0 call class Lua.Table Lua.RT::MetaOf(object) stloc.0
    ldloc.0 brfalse.s none
    ldloc.0 ldarg.1 callvirt instance object Lua.Table::Get(object) ret
  none:
    ldnull ret }

  // ---- indexing with __index (iterative; bounded chain) ----
  .method public hidebysig static object Index(object obj, object key) cil managed
  { .maxstack 8
    .locals init (object cur, class Lua.Table t, object raw, object h, int32 depth)
    ldarg.0 stloc.0
    ldc.i4.0 stloc.s 4
  loop:
    ldloc.s 4 ldc.i4 2000 blt.s okdepth
    ldstr "'__index' chain too long; possible loop" newobj instance void Lua.LuaError::.ctor(object) throw
  okdepth:
    ldloc.s 4 ldc.i4.1 add stloc.s 4
    ldloc.0 isinst Lua.Table stloc.1
    ldloc.1 brfalse.s notTable
    ldloc.1 ldarg.1 callvirt instance object Lua.Table::Get(object) stloc.2
    ldloc.2 brfalse.s tryMeta
    ldloc.2 ret
  tryMeta:
    ldloc.0 ldstr "__index" call object Lua.RT::GetMeta(object, string) stloc.3
    ldloc.3 brtrue.s haveHandler
    ldnull ret
  notTable:
    ldloc.0 ldstr "__index" call object Lua.RT::GetMeta(object, string) stloc.3
    ldloc.3 brtrue.s haveHandler
    ldstr "attempt to index a " ldloc.0 call string Lua.RT::TypeName(object) ldstr " value"
    call string [System.Runtime]System.String::Concat(string, string, string)
    newobj instance void Lua.LuaError::.ctor(object) throw
  haveHandler:
    ldloc.3 isinst Lua.Closure brfalse.s chainTable
    ldloc.3 ldloc.0 ldarg.1 call object[] Lua.RT::Pair(object, object) call object[] Lua.RT::Call(object, object[]) call object Lua.RT::First(object[]) ret
  chainTable:
    ldloc.3 stloc.0
    br loop }

  .method public hidebysig static void SetIndex(object obj, object key, object val) cil managed
  { .maxstack 8
    .locals init (object cur, class Lua.Table t, object existing, object h, int32 depth)
    ldarg.0 stloc.0
    ldc.i4.0 stloc.s 4
  loop:
    ldloc.s 4 ldc.i4 2000 blt.s okdepth
    ldstr "'__newindex' chain too long; possible loop" newobj instance void Lua.LuaError::.ctor(object) throw
  okdepth:
    ldloc.s 4 ldc.i4.1 add stloc.s 4
    ldloc.0 isinst Lua.Table stloc.1
    ldloc.1 brfalse.s notTable
    ldloc.1 ldarg.1 callvirt instance object Lua.Table::Get(object) stloc.2
    ldloc.2 brtrue.s rawset
    ldloc.0 ldstr "__newindex" call object Lua.RT::GetMeta(object, string) stloc.3
    ldloc.3 brfalse.s rawset
    br.s haveHandler
  notTable:
    ldloc.0 ldstr "__newindex" call object Lua.RT::GetMeta(object, string) stloc.3
    ldloc.3 brtrue.s haveHandler
    ldstr "attempt to index a " ldloc.0 call string Lua.RT::TypeName(object) ldstr " value"
    call string [System.Runtime]System.String::Concat(string, string, string)
    newobj instance void Lua.LuaError::.ctor(object) throw
  haveHandler:
    ldloc.3 isinst Lua.Closure brfalse.s chainTable
    ldloc.3
    ldc.i4.3 newarr [System.Runtime]System.Object
    dup ldc.i4.0 ldloc.0 stelem.ref
    dup ldc.i4.1 ldarg.1 stelem.ref
    dup ldc.i4.2 ldarg.2 stelem.ref
    call object[] Lua.RT::Call(object, object[]) pop
    ret
  chainTable:
    ldloc.3 stloc.0
    br loop
  rawset:
    ldloc.1 ldarg.1 ldarg.2 callvirt instance void Lua.Table::Set(object, object) ret }

  // ---- setmetatable / getmetatable ----
  .method public hidebysig static object[] B_setmetatable(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (class Lua.Table t)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) castclass Lua.Table stloc.0
    // protected metatable: refuse if current one has __metatable
    ldloc.0 ldfld class Lua.Table Lua.Table::meta brfalse.s ok
    ldloc.0 ldfld class Lua.Table Lua.Table::meta ldstr "__metatable" callvirt instance object Lua.Table::Get(object) brfalse.s ok
    ldstr "cannot change a protected metatable" newobj instance void Lua.LuaError::.ctor(object) throw
  ok:
    ldloc.0 ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) isinst Lua.Table
    stfld class Lua.Table Lua.Table::meta
    ldloc.0 call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] B_getmetatable(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (object v, class Lua.Table mt, object prot)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) stloc.0
    ldloc.0 call class Lua.Table Lua.RT::MetaOf(object) stloc.1
    ldloc.1 brfalse.s none
    ldloc.1 ldstr "__metatable" callvirt instance object Lua.Table::Get(object) stloc.2
    ldloc.2 brfalse.s retmeta
    ldloc.2 call object[] Lua.RT::One(object) ret
  retmeta:
    ldloc.1 call object[] Lua.RT::One(object) ret
  none:
    ldnull call object[] Lua.RT::One(object) ret }

  // debug.getmetatable == raw metatable (ignores __metatable)
  .method public hidebysig static object[] D_getmetatable(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call class Lua.Table Lua.RT::MetaOf(object)
    call object[] Lua.RT::One(object) ret }

  // debug.setmetatable(v, mt): also sets per-type metatables
  .method public hidebysig static object[] D_setmetatable(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (object v, class Lua.Table mt, class Lua.Table t)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) stloc.0
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) isinst Lua.Table stloc.1
    ldloc.0 isinst Lua.Table stloc.2
    ldloc.2 brfalse.s typed
    ldloc.2 ldloc.1 stfld class Lua.Table Lua.Table::meta
    ldloc.0 call object[] Lua.RT::One(object) ret
  typed:
    ldsfld class Lua.Table Lua.RT::TypeMeta ldloc.0 call string Lua.RT::TypeName(object) ldloc.1
    callvirt instance void Lua.Table::Set(object, object)
    ldloc.0 call object[] Lua.RT::One(object) ret }

  // ---- function call: obj must be Lua.Closure (or have __call) ----
  // build "<pre><TypeName(v)><post>" and append " (hint)" when hint is non-null.
  // Gives Lua-style messages like: attempt to call a nil value (global 'x')
  .method public hidebysig static string ErrMsg(string pre, object v, string post, string hint) cil managed
  { .maxstack 8
    .locals init (string s)
    ldarg.0 ldarg.1 call string Lua.RT::TypeName(object) ldarg.2
    call string [System.Runtime]System.String::Concat(string, string, string) stloc.0
    ldarg.3 brfalse.s done
    ldloc.0 ldstr " (" ldarg.3 ldstr ")"
    call string [System.Runtime]System.String::Concat(string, string, string, string) stloc.0
  done:
    ldloc.0 ret }

  // Call, but with a source description of the callee so a failed call reads
  // "attempt to call a nil value (global 'foo')". Delegates to Call on success.
  .method public hidebysig static object[] CallH(object fn, object[] args, string hint) cil managed
  { .maxstack 8
    ldarg.0 isinst Lua.Closure brtrue.s cok
    ldarg.0 ldstr "__call" call object Lua.RT::GetMeta(object, string) brtrue.s cok
    ldstr "attempt to call a " ldarg.0 ldstr " value" ldarg.2
    call string Lua.RT::ErrMsg(string, object, string, string)
    newobj instance void Lua.LuaError::.ctor(object) throw
  cok:
    ldarg.0 ldarg.1 tail. call object[] Lua.RT::Call(object, object[]) ret }

  // CallH plus call-name tracking for debug.getinfo(level, "n"). Used at
  // NON-tail call sites only: tail calls lose their name, exactly like Lua.
  .method public hidebysig static object[] CallN(object fn, object[] args, string hint) cil managed
  { .maxstack 8
    .locals init (object[] r)
    ldarg.2 call void [luabridge]LuaBridge.Engine::PushCallName(string)
    .try
    {
      ldarg.0 ldarg.1 ldarg.2 call object[] Lua.RT::CallH(object, object[], string)
      stloc.0 leave.s cn_done
    }
    finally
    {
      call void [luabridge]LuaBridge.Engine::PopCallName()
      endfinally
    }
  cn_done:
    ldloc.0 ret }

  // Index, but with a source description of the indexed object.
  .method public hidebysig static object IndexH(object obj, object key, string hint) cil managed
  { .maxstack 8
    ldarg.0 isinst Lua.Table brtrue.s iok
    ldarg.0 ldstr "__index" call object Lua.RT::GetMeta(object, string) brtrue.s iok
    ldstr "attempt to index a " ldarg.0 ldstr " value" ldarg.2
    call string Lua.RT::ErrMsg(string, object, string, string)
    newobj instance void Lua.LuaError::.ctor(object) throw
  iok:
    ldarg.0 ldarg.1 call object Lua.RT::Index(object, object) ret }

  // SetIndex with a source description of the assigned object.
  .method public hidebysig static void SetIndexH(object obj, object key, object val, string hint) cil managed
  { .maxstack 8
    ldarg.0 isinst Lua.Table brtrue.s sok
    ldarg.0 ldstr "__newindex" call object Lua.RT::GetMeta(object, string) brtrue.s sok
    ldstr "attempt to index a " ldarg.0 ldstr " value" ldarg.3
    call string Lua.RT::ErrMsg(string, object, string, string)
    newobj instance void Lua.LuaError::.ctor(object) throw
  sok:
    ldarg.0 ldarg.1 ldarg.2 call void Lua.RT::SetIndex(object, object, object) ret }

  .method public hidebysig static object[] Call(object fn, object[] args) cil managed
  { .maxstack 8
    .locals init (class Lua.Closure c, object h)
    ldarg.0 isinst Lua.Closure brtrue.s ok
    ldarg.0 ldstr "__call" call object Lua.RT::GetMeta(object, string) stloc.1
    ldloc.1 brfalse.s err
    ldloc.1 ldarg.0 ldarg.1 call object[] Lua.RT::Cons(object, object[]) call object[] Lua.RT::Call(object, object[]) ret
  err:
    ldstr "attempt to call a " ldarg.0 call string Lua.RT::TypeName(object) ldstr " value"
    call string [System.Runtime]System.String::Concat(string, string, string)
    newobj instance void Lua.LuaError::.ctor(object)
    throw
  ok:
    ldarg.0 castclass Lua.Closure stloc.0
    ldloc.0 ldfld class Lua.Func Lua.Closure::fn
    ldloc.0 ldfld object[] Lua.Closure::ups
    ldarg.1
    tail. callvirt instance object[] Lua.Func::Invoke(object[], object[])
    ret }

  // first result or nil from a result array
  .method public hidebysig static object First(object[] r) cil managed
  { .maxstack 8
    ldarg.0 brfalse.s none
    ldarg.0 ldlen conv.i4 ldc.i4.0 ble.s none
    ldarg.0 ldc.i4.0 ldelem.ref ret
  none:
    ldnull ret }

  // ---- builtin: print ----
  .method public hidebysig static object[] Print(object[] upvals, object[] args) cil managed
  {
    .maxstack 8
    .locals init (int32 i, class [System.Runtime]System.Text.StringBuilder sb)
    newobj instance void [System.Runtime]System.Text.StringBuilder::.ctor()
    stloc.1
    ldc.i4.0 stloc.0
  loop:
    ldloc.0 ldarg.1 ldlen conv.i4 bge.s done
    ldloc.0 brfalse.s noTab
    ldloc.1 ldstr "\t" callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(string) pop
  noTab:
    ldloc.1
    ldarg.1 ldloc.0 ldelem.ref call string Lua.RT::ToStr(object)
    callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(string) pop
    ldloc.0 ldc.i4.1 add stloc.0
    br.s loop
  done:
    ldloc.1 callvirt instance string [System.Runtime]System.Object::ToString()
    call void [System.Console]System.Console::WriteLine(string)
    ldsfld object[] Lua.RT::EMPTY
    ret
  }

  // ---- builtin: tostring ----
  .method public hidebysig static object[] B_tostring(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldc.i4.1 newarr [System.Runtime]System.Object
    dup ldc.i4.0
    ldarg.1 call object Lua.RT::First(object[]) call string Lua.RT::ToStr(object)
    stelem.ref ret }

  // ---- builtin: type ----
  .method public hidebysig static object[] B_type(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (object v)
    ldarg.1 call object Lua.RT::First(object[]) stloc.0
    ldc.i4.1 newarr [System.Runtime]System.Object
    dup ldc.i4.0
    ldloc.0 call string Lua.RT::TypeName(object)
    stelem.ref ret }

  .method public hidebysig static string TypeName(object v) cil managed
  { .maxstack 8
    ldarg.0 brfalse.s isnil
    ldarg.0 isinst [System.Runtime]System.Boolean brtrue.s isbool
    ldarg.0 isinst [System.Runtime]System.Double brtrue.s isnum
    ldarg.0 isinst [System.Runtime]System.String brtrue.s isstr
    ldarg.0 isinst Lua.Table brtrue.s istab
    ldarg.0 isinst Lua.Closure brtrue.s isfun
    ldarg.0 isinst [luabridge]LuaBridge.Coro brtrue.s isco
    ldstr "userdata" ret
  isnil: ldstr "nil" ret
  isbool: ldstr "boolean" ret
  isnum: ldstr "number" ret
  isstr: ldstr "string" ret
  istab: ldstr "table" ret
  isco: ldstr "thread" ret
  isfun: ldstr "function" ret }

  // args[i] or nil
  .method public hidebysig static object Arg(object[] a, int32 i) cil managed
  { .maxstack 8
    ldarg.0 brfalse.s none
    ldarg.1 ldarg.0 ldlen conv.i4 bge.s none
    ldarg.1 ldc.i4.0 blt.s none
    ldarg.0 ldarg.1 ldelem.ref ret
  none: ldnull ret }

  // subarray a[start..] (start>=0)
  .method public hidebysig static object[] Rest(object[] a, int32 start) cil managed
  { .maxstack 8
    .locals init (int32 n, object[] r, int32 i)
    ldarg.0 ldlen conv.i4 ldarg.1 sub stloc.0
    ldloc.0 ldc.i4.0 bgt.s ok
    ldsfld object[] Lua.RT::EMPTY ret
  ok:
    ldloc.0 newarr [System.Runtime]System.Object stloc.1
    ldc.i4.0 stloc.2
  loop:
    ldloc.2 ldloc.0 bge.s done
    ldloc.1 ldloc.2
    ldarg.0 ldarg.1 ldloc.2 add ldelem.ref
    stelem.ref
    ldloc.2 ldc.i4.1 add stloc.2
    br.s loop
  done:
    ldloc.1 ret }

  // concatenate two object[]
  .method public hidebysig static object[] Cat(object[] a, object[] b) cil managed
  { .maxstack 8
    .locals init (int32 na, int32 nb, object[] r, int32 i)
    ldarg.0 ldlen conv.i4 stloc.0
    ldarg.1 ldlen conv.i4 stloc.1
    ldloc.0 ldloc.1 add newarr [System.Runtime]System.Object stloc.2
    ldarg.0 ldc.i4.0 ldloc.2 ldc.i4.0 ldloc.0
    call void [System.Runtime]System.Array::Copy(class [System.Runtime]System.Array, int32, class [System.Runtime]System.Array, int32, int32)
    ldarg.1 ldc.i4.0 ldloc.2 ldloc.0 ldloc.1
    call void [System.Runtime]System.Array::Copy(class [System.Runtime]System.Array, int32, class [System.Runtime]System.Array, int32, int32)
    ldloc.2 ret }

  // append vals into table t starting at 1-based index 'start'
  .method public hidebysig static void AppendList(class Lua.Table t, int32 start, object[] vals) cil managed
  { .maxstack 8
    .locals init (int32 i)
    ldc.i4.0 stloc.0
  loop:
    ldloc.0 ldarg.2 ldlen conv.i4 bge.s done
    ldarg.0
    ldarg.1 ldloc.0 add conv.r8 box [System.Runtime]System.Double
    ldarg.2 ldloc.0 ldelem.ref
    callvirt instance void Lua.Table::Set(object, object)
    ldloc.0 ldc.i4.1 add stloc.0
    br.s loop
  done: ret }

  // {a, b}
  .method public hidebysig static object[] Pair(object a, object b) cil managed
  { .maxstack 8
    ldc.i4.2 newarr [System.Runtime]System.Object
    dup ldc.i4.0 ldarg.0 stelem.ref
    dup ldc.i4.1 ldarg.1 stelem.ref ret }

  // prepend head to tail -> {head, *tail}
  .method public hidebysig static object[] Cons(object head, object[] tail) cil managed
  { .maxstack 8
    .locals init (int32 n, object[] r)
    ldarg.1 ldlen conv.i4 stloc.0
    ldloc.0 ldc.i4.1 add newarr [System.Runtime]System.Object stloc.1
    ldloc.1 ldc.i4.0 ldarg.0 stelem.ref
    ldarg.1 ldc.i4.0 ldloc.1 ldc.i4.1 ldloc.0
    call void [System.Runtime]System.Array::Copy(class [System.Runtime]System.Array, int32, class [System.Runtime]System.Array, int32, int32)
    ldloc.1 ret }

  // wrap a single object into object[1]
  .method public hidebysig static object[] One(object v) cil managed
  { .maxstack 8
    ldc.i4.1 newarr [System.Runtime]System.Object
    dup ldc.i4.0 ldarg.0 stelem.ref ret }

  // ---- builtin: tonumber ----
  .method public hidebysig static object[] B_tonumber(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (object v, float64 d)
    ldarg.1 call object Lua.RT::First(object[]) stloc.0
    ldloc.0 isinst [System.Runtime]System.Double brfalse.s notnum
    ldloc.0 call object[] Lua.RT::One(object) ret
  notnum:
    ldloc.0 isinst [System.Runtime]System.String brtrue.s isstr
    ldnull call object[] Lua.RT::One(object) ret
  isstr:
    // tonumber(s, base) ?
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) brtrue.s withBase
    ldloc.0 castclass [System.Runtime]System.String call object [luabridge]LuaBridge.Engine::Str2Num(string)
    call object[] Lua.RT::One(object) ret
  withBase:
    ldloc.0 castclass [System.Runtime]System.String
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    call object [luabridge]LuaBridge.Engine::Str2NumBase(string, float64)
    call object[] Lua.RT::One(object) ret }

  // ---- builtin: error (carries the raw value) ----
  .method public hidebysig static object[] B_error(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    newobj instance void Lua.LuaError::.ctor(object)
    throw }

  // ---- builtin: assert ----
  .method public hidebysig static object[] B_assert(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (object msg)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call bool Lua.RT::Truthy(object)
    brtrue.s ok
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) stloc.0
    ldloc.0 brtrue.s hasMsg
    ldstr "assertion failed!" stloc.0
  hasMsg:
    ldloc.0 newobj instance void Lua.LuaError::.ctor(object)
    throw
  ok:
    ldarg.1 ret }

  // ---- builtin: pcall(f, ...) -> true,results | false,err ----
  .method public hidebysig static object[] B_pcall(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (object[] rest, object[] res, object[] result, class Lua.LuaError le, class [System.Runtime]System.Exception ex)
    ldarg.1 ldc.i4.1 call object[] Lua.RT::Rest(object[], int32) stloc.0
    .try
    {
      ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
      ldloc.0 call object[] Lua.RT::Call(object, object[]) stloc.1
      ldc.i4.1 box [System.Runtime]System.Boolean ldloc.1 call object[] Lua.RT::Cons(object, object[]) stloc.2
      leave done
    }
    catch Lua.LuaError
    {
      stloc.3
      ldc.i4.0 box [System.Runtime]System.Boolean ldloc.3 ldfld object Lua.LuaError::errval call object[] Lua.RT::Pair(object, object) stloc.2
      leave done
    }
    catch [System.Runtime]System.Exception
    {
      stloc.s 4
      ldc.i4.0 box [System.Runtime]System.Boolean ldloc.s 4 callvirt instance string [System.Runtime]System.Exception::get_Message() call object[] Lua.RT::Pair(object, object) stloc.2
      leave done
    }
  done:
    ldloc.2 ret }

  // ---- builtin: xpcall(f, handler, ...) -> true,results | false,handler(err) ----
  .method public hidebysig static object[] B_xpcall(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (object hf, object[] rest, object[] res, object[] result,
                  object errv, class Lua.LuaError le, class [System.Runtime]System.Exception ex)
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) stloc.0
    ldarg.1 ldc.i4.2 call object[] Lua.RT::Rest(object[], int32) stloc.1
    .try
    {
      ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
      ldloc.1 call object[] Lua.RT::Call(object, object[]) stloc.2
      ldc.i4.1 box [System.Runtime]System.Boolean ldloc.2 call object[] Lua.RT::Cons(object, object[]) stloc.3
      leave done
    }
    catch Lua.LuaError
    {
      ldfld object Lua.LuaError::errval stloc.s 4
      leave handle
    }
    catch [System.Runtime]System.Exception
    {
      callvirt instance string [System.Runtime]System.Exception::get_Message() stloc.s 4
      leave handle
    }
  handle:
    ldc.i4.0 box [System.Runtime]System.Boolean
    ldloc.0 ldloc.s 4 call object[] Lua.RT::One(object) call object[] Lua.RT::Call(object, object[]) call object Lua.RT::First(object[])
    call object[] Lua.RT::Pair(object, object) stloc.3
  done:
    ldloc.3 ret }

  // ---- builtin: require(name) -> the standard library table of that name ----
  .method public hidebysig static object[] B_require(object[] upvals, object[] args) cil managed
  { .maxstack 8
    // full resolution lives in the bridge: package.loaded -> preload ->
    // package.path (Lua files) -> compiled <name>.dll. Builtin libs are found
    // through package.loaded (prepopulated in InitLibs).
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object)
    call object[] [luabridge]LuaBridge.Engine::Require(string) ret }

  // package.searchpath(name, path [,sep [,rep]])
  .method public hidebysig static object[] PKG_searchpath(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object)
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32)
    ldarg.1 ldc.i4.2 call object Lua.RT::Arg(object[], int32) isinst [System.Runtime]System.String
    ldarg.1 ldc.i4.3 call object Lua.RT::Arg(object[], int32) isinst [System.Runtime]System.String
    call object[] [luabridge]LuaBridge.Engine::PkgSearchPath(string, object, string, string) ret }

  // package.loadlib(lib, func) -> nil, msg, "absent" (no dynamic C libraries)
  .method public hidebysig static object[] PKG_loadlib(object[] u, object[] a) cil managed
  { .maxstack 8 call object[] [luabridge]LuaBridge.Engine::PkgLoadlib() ret }

  // moduleinfo(name) -> table describing a loaded compiled module, or nil
  .method public hidebysig static object[] B_moduleinfo(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object)
    call object [luabridge]LuaBridge.Engine::ModuleInfoTable(string)
    call object[] Lua.RT::One(object) ret }

  // ---- debug library stubs ----
  .method public hidebysig static object[] D_traceback(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) dup brtrue.s ok
    pop ldstr "" call object[] Lua.RT::One(object) ret
  ok:
    call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] D_getinfo(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (class Lua.Table t, string src, int32 lvl, string nm)
    // source name of an interpreter-loaded function, else "=?"
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    call string [luabridge]LuaBridge.Engine::FuncSource(object) stloc.1
    ldloc.1 brtrue.s havesrc
    ldstr "=?" stloc.1
  havesrc:
    newobj instance void Lua.Table::.ctor() stloc.0
    ldloc.0 ldstr "currentline" ldc.r8 -1.0 box [System.Runtime]System.Double callvirt instance void Lua.Table::Set(object, object)
    ldloc.0 ldstr "source" ldloc.1 callvirt instance void Lua.Table::Set(object, object)
    ldloc.0 ldstr "short_src" ldloc.1 callvirt instance void Lua.Table::Set(object, object)
    ldloc.0 ldstr "what" ldstr "Lua" callvirt instance void Lua.Table::Set(object, object)
    // getinfo(level, ...): name/namewhat from the call-name stack
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) isinst [System.Runtime]System.Double
    brfalse.s gi_noname
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) unbox.any [System.Runtime]System.Double conv.i4 stloc.2
    ldloc.2 call string [luabridge]LuaBridge.Engine::CallName(int32) stloc.3
    ldloc.3 brfalse.s gi_noname
    ldloc.0 ldstr "name" ldloc.3 callvirt instance void Lua.Table::Set(object, object)
    ldloc.0 ldstr "namewhat" ldloc.2 call string [luabridge]LuaBridge.Engine::CallNameWhat(int32) callvirt instance void Lua.Table::Set(object, object)
  gi_noname:
    ldloc.0 call object[] Lua.RT::One(object) ret }

  // debug.getupvalue(f, n) -> (name, value) | nil
  // Compiled closures carry their own Cell upvalues + names; interpreter-loaded
  // ones are introspected through the bridge (Lua-CSharp LuaClosure).
  .method public hidebysig static object[] D_getupvalue(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (class Lua.Closure c, int32 n)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) isinst Lua.Closure stloc.0
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) conv.i4 stloc.1
    ldloc.0 brfalse.s gu_interp
    ldloc.0 ldfld object[] Lua.Closure::upnames brfalse.s gu_interp
    ldloc.1 ldc.i4.1 blt.s gu_nil
    ldloc.1 ldloc.0 ldfld object[] Lua.Closure::ups ldlen conv.i4 bgt.s gu_nil
    ldloc.0 ldfld object[] Lua.Closure::upnames ldloc.1 ldc.i4.1 sub ldelem.ref
    ldloc.0 ldfld object[] Lua.Closure::ups ldloc.1 ldc.i4.1 sub ldelem.ref castclass Lua.Cell ldfld object Lua.Cell::v
    call object[] Lua.RT::Pair(object, object) ret
  gu_nil:
    ldsfld object[] Lua.RT::EMPTY ret
  gu_interp:
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) ldloc.1
    call object[] [luabridge]LuaBridge.Engine::GetUpvalue(object, int32) ret }

  // debug.setupvalue(f, n, v) -> name | nil
  .method public hidebysig static object[] D_setupvalue(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (class Lua.Closure c, int32 n)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) isinst Lua.Closure stloc.0
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) conv.i4 stloc.1
    ldloc.0 brfalse.s su_interp
    ldloc.0 ldfld object[] Lua.Closure::upnames brfalse.s su_interp
    ldloc.1 ldc.i4.1 blt.s su_nil
    ldloc.1 ldloc.0 ldfld object[] Lua.Closure::ups ldlen conv.i4 bgt.s su_nil
    ldloc.0 ldfld object[] Lua.Closure::ups ldloc.1 ldc.i4.1 sub ldelem.ref castclass Lua.Cell
    ldarg.1 ldc.i4.2 call object Lua.RT::Arg(object[], int32) stfld object Lua.Cell::v
    ldloc.0 ldfld object[] Lua.Closure::upnames ldloc.1 ldc.i4.1 sub ldelem.ref call object[] Lua.RT::One(object) ret
  su_nil:
    ldsfld object[] Lua.RT::EMPTY ret
  su_interp:
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) ldloc.1
    ldarg.1 ldc.i4.2 call object Lua.RT::Arg(object[], int32)
    call object[] [luabridge]LuaBridge.Engine::SetUpvalue(object, int32, object) ret }

  // generic no-op returning nil
  .method public hidebysig static object[] Nop(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldsfld object[] Lua.RT::EMPTY ret }

  // ---- os library ----
  .method public hidebysig static object[] OS_time(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    call float64 [luabridge]LuaBridge.Engine::OsTime(object)
    box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] OS_clock(object[] upvals, object[] args) cil managed
  { .maxstack 8
    call int64 [System.Runtime]System.Environment::get_TickCount64()
    conv.r8 ldc.r8 1000.0 div box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] OS_date(object[] upvals, object[] args) cil managed
  { .maxstack 8
    // format (arg0, may be nil), time (arg1, may be nil)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) dup brtrue.s dt_have
    pop ldnull br.s dt_cont
  dt_have:
    call string Lua.RT::ToStr(object)
  dt_cont:
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32)
    call object [luabridge]LuaBridge.Engine::OsDate(string, object)
    call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] OS_getenv(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object)
    call string [System.Runtime]System.Environment::GetEnvironmentVariable(string)
    call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] OS_exit(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (object c, int32 code)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) stloc.0
    ldc.i4.0 stloc.1
    ldloc.0 isinst [System.Runtime]System.Double brfalse.s notnum
    ldloc.0 unbox.any [System.Runtime]System.Double conv.i4 stloc.1
  notnum:
    ldloc.0 isinst [System.Runtime]System.Boolean brfalse.s doexit
    ldloc.0 unbox.any [System.Runtime]System.Boolean brtrue.s doexit
    ldc.i4.1 stloc.1
  doexit:
    ldloc.1 call void [System.Runtime]System.Environment::Exit(int32)
    ldsfld object[] Lua.RT::EMPTY ret }

  .method public hidebysig static object[] OS_difftime(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    sub box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  // ---- math extras ----
  .method public hidebysig static object[] M_fmod(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    rem box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_modf(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (float64 x, float64 ip, object[] r)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) stloc.0
    ldloc.0 call float64 [System.Runtime]System.Math::Truncate(float64) stloc.1
    ldc.i4.2 newarr [System.Runtime]System.Object stloc.2
    ldloc.2 ldc.i4.0 ldloc.1 box [System.Runtime]System.Double stelem.ref
    ldloc.2 ldc.i4.1 ldloc.0 ldloc.1 sub box [System.Runtime]System.Double stelem.ref
    ldloc.2 ret }

  .method public hidebysig static object[] M_log(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (float64 x, object b)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) stloc.0
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) stloc.1
    ldloc.1 brtrue.s withbase
    ldloc.0 call float64 [System.Runtime]System.Math::Log(float64) box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret
  withbase:
    ldloc.0 ldloc.1 call float64 Lua.RT::ToNum(object) call float64 [System.Runtime]System.Math::Log(float64, float64)
    box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_exp(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    call float64 [System.Runtime]System.Math::Exp(float64) box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_tan(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    call float64 [System.Runtime]System.Math::Tan(float64) box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  // math.atan(y [, x]) -> Atan2(y,x) when x given (Lua 5.3+), else Atan(y)
  .method public hidebysig static object[] M_atan(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) brtrue.s two
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    call float64 [System.Runtime]System.Math::Atan(float64) box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret
  two:
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    call float64 [System.Runtime]System.Math::Atan2(float64, float64) box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_atan2(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    call float64 [System.Runtime]System.Math::Atan2(float64, float64) box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_asin(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    call float64 [System.Runtime]System.Math::Asin(float64) box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_acos(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    call float64 [System.Runtime]System.Math::Acos(float64) box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_deg(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    ldc.r8 57.295779513082323 mul box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_rad(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    ldc.r8 0.017453292519943295 mul box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_pow(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    call float64 [System.Runtime]System.Math::Pow(float64, float64) box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_sinh(object[] upvals, object[] args) cil managed
  { .maxstack 8 ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    call float64 [System.Runtime]System.Math::Sinh(float64) box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }
  .method public hidebysig static object[] M_cosh(object[] upvals, object[] args) cil managed
  { .maxstack 8 ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    call float64 [System.Runtime]System.Math::Cosh(float64) box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }
  .method public hidebysig static object[] M_tanh(object[] upvals, object[] args) cil managed
  { .maxstack 8 ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    call float64 [System.Runtime]System.Math::Tanh(float64) box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  // math.ldexp(m, e) = m * 2^e
  .method public hidebysig static object[] M_ldexp(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) conv.i4
    call float64 [System.Runtime]System.Math::ScaleB(float64, int32) box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  // math.frexp(x) -> m, e  with x = m*2^e and 0.5<=|m|<1 (or 0,0)
  .method public hidebysig static object[] M_frexp(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (float64 x, float64 ax, int32 e, object[] r)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) stloc.0
    ldc.i4.2 newarr [System.Runtime]System.Object stloc.3
    ldloc.0 ldc.r8 0.0 ceq ldloc.0 call bool [System.Runtime]System.Double::IsNaN(float64) or
    ldloc.0 call bool [System.Runtime]System.Double::IsInfinity(float64) or brfalse.s normal
    ldloc.3 ldc.i4.0 ldloc.0 box [System.Runtime]System.Double stelem.ref
    ldloc.3 ldc.i4.1 ldc.r8 0.0 box [System.Runtime]System.Double stelem.ref
    ldloc.3 ret
  normal:
    ldloc.0 call float64 [System.Runtime]System.Math::Abs(float64) stloc.1
    ldloc.1 call float64 [System.Runtime]System.Math::Log2(float64) call float64 [System.Runtime]System.Math::Floor(float64) conv.i4 ldc.i4.1 add stloc.2
    ldloc.3 ldc.i4.0
    ldloc.0 ldloc.2 neg call float64 [System.Runtime]System.Math::ScaleB(float64, int32)
    box [System.Runtime]System.Double stelem.ref
    ldloc.3 ldc.i4.1 ldloc.2 conv.r8 box [System.Runtime]System.Double stelem.ref
    ldloc.3 ret }

  .method public hidebysig static object[] M_type(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (object v, float64 d)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) stloc.0
    ldloc.0 isinst [System.Runtime]System.Double brtrue.s isnum
    ldnull call object[] Lua.RT::One(object) ret
  isnum:
    ldloc.0 unbox.any [System.Runtime]System.Double stloc.1
    ldloc.1 call float64 [System.Runtime]System.Math::Floor(float64) ldloc.1 ceq brfalse.s flt
    ldloc.1 call bool [System.Runtime]System.Double::IsInfinity(float64) brtrue.s flt
    ldstr "integer" call object[] Lua.RT::One(object) ret
  flt:
    ldstr "float" call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_tointeger(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (object v, float64 d)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) stloc.0
    ldloc.0 isinst [System.Runtime]System.Double brfalse.s no
    ldloc.0 unbox.any [System.Runtime]System.Double stloc.1
    ldloc.1 call float64 [System.Runtime]System.Math::Floor(float64) ldloc.1 ceq brfalse.s no
    ldloc.1 box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret
  no:
    ldnull call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_random(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (int32 n, float64 lo, float64 hi, float64 r)
    ldarg.1 ldlen conv.i4 stloc.0
    ldsfld class [System.Runtime]System.Random Lua.RT::RNG call instance float64 [System.Runtime]System.Random::NextDouble() stloc.3
    ldloc.0 brtrue.s hasArgs
    ldloc.3 box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret
  hasArgs:
    ldloc.0 ldc.i4.1 bgt.s twoArgs
    ldc.r8 1.0 stloc.1
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) stloc.2
    br.s pick
  twoArgs:
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) stloc.1
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) stloc.2
  pick:
    ldloc.1 ldloc.3 ldloc.2 ldloc.1 sub ldc.r8 1.0 add mul call float64 [System.Runtime]System.Math::Floor(float64) add
    box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_randomseed(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) dup brtrue.s hasSeed
    pop newobj instance void [System.Runtime]System.Random::.ctor() stsfld class [System.Runtime]System.Random Lua.RT::RNG
    ldsfld object[] Lua.RT::EMPTY ret
  hasSeed:
    call float64 Lua.RT::ToNum(object) conv.i4
    newobj instance void [System.Runtime]System.Random::.ctor(int32) stsfld class [System.Runtime]System.Random Lua.RT::RNG
    ldsfld object[] Lua.RT::EMPTY ret }

  .method public hidebysig static object[] S_reverse(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (string s, char[] cs)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object) stloc.0
    ldloc.0 callvirt instance char[] [System.Runtime]System.String::ToCharArray() stloc.1
    ldloc.1 call void [System.Runtime]System.Array::Reverse(class [System.Runtime]System.Array)
    ldloc.1 newobj instance void [System.Runtime]System.String::.ctor(char[])
    call object[] Lua.RT::One(object) ret }

  // ================= coroutine library (bridge, thread-based) =================
  .method public hidebysig static object[] Co_create(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    call object [luabridge]LuaBridge.Engine::CoCreate(object) call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] Co_resume(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    ldarg.1 ldc.i4.1 call object[] Lua.RT::Rest(object[], int32)
    call object[] [luabridge]LuaBridge.Engine::Resume(object, object[]) ret }

  .method public hidebysig static object[] Co_yield(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 call object[] [luabridge]LuaBridge.Engine::Yield(object[]) ret }

  .method public hidebysig static object[] Co_status(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    call string [luabridge]LuaBridge.Engine::Status(object) call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] Co_wrap(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    call object [luabridge]LuaBridge.Engine::Wrap(object) call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] Co_running(object[] u, object[] a) cil managed
  { .maxstack 8
    call object[] [luabridge]LuaBridge.Engine::Running() ret }

  .method public hidebysig static object[] Co_isyieldable(object[] u, object[] a) cil managed
  { .maxstack 8
    call bool [luabridge]LuaBridge.Engine::IsYieldable() box [System.Runtime]System.Boolean call object[] Lua.RT::One(object) ret }

  // ================= bit32 library (32-bit unsigned) =================
  // value -> uint32 (as int64 in [0, 2^32))
  .method public hidebysig static int64 BU32(object o) cil managed
  { .maxstack 8
    ldarg.0 call float64 Lua.RT::ToNum(object) conv.i8 ldc.i8 4294967295 and ret }

  .method public hidebysig static object BoxU32(int64 v) cil managed
  { .maxstack 8
    ldarg.0 ldc.i8 4294967295 and conv.r8 box [System.Runtime]System.Double ret }

  .method public hidebysig static object[] BT_band(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (int64 acc, int32 i, int32 n)
    ldarg.1 ldlen conv.i4 stloc.2
    ldc.i8 4294967295 stloc.0 ldc.i4.0 stloc.1
  loop:
    ldloc.1 ldloc.2 bge.s done
    ldloc.0 ldarg.1 ldloc.1 ldelem.ref call int64 Lua.RT::BU32(object) and stloc.0
    ldloc.1 ldc.i4.1 add stloc.1 br.s loop
  done:
    ldloc.0 call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] BT_bor(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (int64 acc, int32 i, int32 n)
    ldarg.1 ldlen conv.i4 stloc.2
    ldc.i8 0 stloc.0 ldc.i4.0 stloc.1
  loop:
    ldloc.1 ldloc.2 bge.s done
    ldloc.0 ldarg.1 ldloc.1 ldelem.ref call int64 Lua.RT::BU32(object) or stloc.0
    ldloc.1 ldc.i4.1 add stloc.1 br.s loop
  done:
    ldloc.0 call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] BT_bxor(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (int64 acc, int32 i, int32 n)
    ldarg.1 ldlen conv.i4 stloc.2
    ldc.i8 0 stloc.0 ldc.i4.0 stloc.1
  loop:
    ldloc.1 ldloc.2 bge.s done
    ldloc.0 ldarg.1 ldloc.1 ldelem.ref call int64 Lua.RT::BU32(object) xor stloc.0
    ldloc.1 ldc.i4.1 add stloc.1 br.s loop
  done:
    ldloc.0 call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] BT_btest(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (int64 acc, int32 i, int32 n)
    ldarg.1 ldlen conv.i4 stloc.2
    ldc.i8 4294967295 stloc.0 ldc.i4.0 stloc.1
  loop:
    ldloc.1 ldloc.2 bge.s done
    ldloc.0 ldarg.1 ldloc.1 ldelem.ref call int64 Lua.RT::BU32(object) and stloc.0
    ldloc.1 ldc.i4.1 add stloc.1 br.s loop
  done:
    ldloc.0 ldc.i8 0 cgt.un box [System.Runtime]System.Boolean call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] BT_bnot(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call int64 Lua.RT::BU32(object)
    not call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret }

  // lshift(x, disp): disp>0 left, disp<0 right (logical); |disp|>=32 -> 0
  .method public hidebysig static object[] BT_lshift(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (int64 x, int32 d)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call int64 Lua.RT::BU32(object) stloc.0
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) conv.i4 stloc.1
    ldloc.1 ldc.i4.s 32 bge.s zero
    ldloc.1 ldc.i4.s -32 ble.s zero
    ldloc.1 ldc.i4.0 blt.s right
    ldloc.0 ldloc.1 shl call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret
  right:
    ldloc.0 ldc.i4.0 ldloc.1 sub shr.un call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret
  zero:
    ldc.i8 0 call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret }

  // rshift(x, disp) == lshift(x, -disp)
  .method public hidebysig static object[] BT_rshift(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (int64 x, int32 d)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call int64 Lua.RT::BU32(object) stloc.0
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) conv.i4 neg stloc.1
    ldloc.1 ldc.i4.s 32 bge.s zero
    ldloc.1 ldc.i4.s -32 ble.s zero
    ldloc.1 ldc.i4.0 blt.s right
    ldloc.0 ldloc.1 shl call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret
  right:
    ldloc.0 ldc.i4.0 ldloc.1 sub shr.un call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret
  zero:
    ldc.i8 0 call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret }

  // arshift(x, disp): arithmetic right (sign from bit 31); disp<0 -> left
  .method public hidebysig static object[] BT_arshift(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (int64 x, int32 d, int32 sx)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call int64 Lua.RT::BU32(object) stloc.0
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) conv.i4 stloc.1
    ldloc.0 conv.i4 stloc.2
    ldloc.1 ldc.i4.0 bge.s nonneg
    // negative disp -> left shift
    ldloc.1 ldc.i4.s -32 ble.s zero
    ldloc.0 ldc.i4.0 ldloc.1 sub shl call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret
  nonneg:
    ldloc.1 ldc.i4.s 31 ble.s doar
    // disp>=32: result is all sign bits
    ldloc.2 ldc.i4.0 blt.s allones
    ldc.i8 0 call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret
  allones:
    ldc.i8 4294967295 call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret
  doar:
    ldloc.2 ldloc.1 shr conv.i8 call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret
  zero:
    ldc.i8 0 call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret }

  // lrotate(x, disp): rotate left by disp mod 32
  .method public hidebysig static object[] BT_lrotate(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (int64 x, int32 d)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call int64 Lua.RT::BU32(object) stloc.0
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) conv.i4 ldc.i4.s 31 and stloc.1
    ldloc.1 brfalse.s nochg
    ldloc.0 ldloc.1 shl
    ldloc.0 ldc.i4.s 32 ldloc.1 sub shr.un
    or call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret
  nochg:
    ldloc.0 call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret }

  // rrotate(x, disp) == lrotate(x, -disp)
  .method public hidebysig static object[] BT_rrotate(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (int64 x, int32 d)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call int64 Lua.RT::BU32(object) stloc.0
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) conv.i4 neg ldc.i4.s 31 and stloc.1
    ldloc.1 brfalse.s nochg
    ldloc.0 ldloc.1 shl
    ldloc.0 ldc.i4.s 32 ldloc.1 sub shr.un
    or call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret
  nochg:
    ldloc.0 call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret }

  // extract(n, field [, width]) -> bits field..field+width-1
  .method public hidebysig static object[] BT_extract(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (int64 n, int32 f, int32 w, int64 mask)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call int64 Lua.RT::BU32(object) stloc.0
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) conv.i4 stloc.1
    ldarg.1 ldc.i4.2 call object Lua.RT::Arg(object[], int32) dup brtrue.s hasW
    pop ldc.i4.1 br.s setW
  hasW:
    call float64 Lua.RT::ToNum(object) conv.i4
  setW:
    stloc.2
    ldloc.1 ldc.i4.0 blt.s bad
    ldloc.2 ldc.i4.1 blt.s bad
    ldloc.1 ldloc.2 add ldc.i4.s 32 ble.s okrange
  bad:
    ldstr "trying to access non-existent bits" newobj instance void Lua.LuaError::.ctor(object) throw
  okrange:
    ldc.i8 1 ldloc.2 shl ldc.i8 1 sub stloc.3
    ldloc.0 ldloc.1 shr.un ldloc.3 and call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret }

  // replace(n, v, field [, width])
  .method public hidebysig static object[] BT_replace(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (int64 n, int64 v, int32 f, int32 w, int64 mask)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call int64 Lua.RT::BU32(object) stloc.0
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call int64 Lua.RT::BU32(object) stloc.1
    ldarg.1 ldc.i4.2 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) conv.i4 stloc.2
    ldarg.1 ldc.i4.3 call object Lua.RT::Arg(object[], int32) dup brtrue.s hasW
    pop ldc.i4.1 br.s setW
  hasW:
    call float64 Lua.RT::ToNum(object) conv.i4
  setW:
    stloc.3
    ldloc.2 ldc.i4.0 blt.s bad
    ldloc.3 ldc.i4.1 blt.s bad
    ldloc.2 ldloc.3 add ldc.i4.s 32 ble.s okrange
  bad:
    ldstr "trying to access non-existent bits" newobj instance void Lua.LuaError::.ctor(object) throw
  okrange:
    ldc.i8 1 ldloc.3 shl ldc.i8 1 sub stloc.s 4
    // n & ~(mask<<f)  |  (v & mask) << f
    ldloc.0 ldloc.s 4 ldloc.2 shl not and
    ldloc.1 ldloc.s 4 and ldloc.2 shl
    or call object Lua.RT::BoxU32(int64) call object[] Lua.RT::One(object) ret }

  // ---- builtin: collectgarbage ----
  // "count" -> approximate KB used; any collecting option runs a real GC pass
  // (and pending finalizers) so dropped file handles are actually released.
  .method public hidebysig static object[] B_collectgarbage(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (string cgopt)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) isinst [System.Runtime]System.String stloc.0
    ldloc.0 ldstr "count" call bool [System.Runtime]System.String::op_Equality(string, string) brfalse.s docollect
    ldc.i4.0 call int64 [System.Runtime]System.GC::GetTotalMemory(bool) conv.r8 ldc.r8 1024.0 div
    box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret
  docollect:
    // finalizable objects need a second pass: collect, run finalizers, collect.
    call void [System.Runtime]System.GC::Collect()
    call void [System.Runtime]System.GC::WaitForPendingFinalizers()
    call void [System.Runtime]System.GC::Collect()
    call void [System.Runtime]System.GC::WaitForPendingFinalizers()
    ldc.r8 0.0 box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  // ---- builtin: select(n, ...) ----
  .method public hidebysig static object[] B_select(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (object first, int32 n)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) stloc.0
    ldloc.0 isinst [System.Runtime]System.String brfalse.s byNum
    ldloc.0 castclass [System.Runtime]System.String ldstr "#"
    call bool [System.Runtime]System.String::op_Equality(string, string) brfalse.s byNum
    ldarg.1 ldlen conv.i4 ldc.i4.1 sub conv.r8 box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret
  byNum:
    ldloc.0 call float64 Lua.RT::ToNum(object) conv.i4 stloc.1
    // negative index counts from the end: n = (#args) + n  (args[0] is the index)
    ldloc.1 ldc.i4.0 bge.s checkpos
    ldloc.1 ldarg.1 ldlen conv.i4 add stloc.1
  checkpos:
    ldloc.1 ldc.i4.1 bge.s doRest
    ldstr "bad argument #1 to 'select' (index out of range)"
    newobj instance void Lua.LuaError::.ctor(object) throw
  doRest:
    ldarg.1 ldloc.1 call object[] Lua.RT::Rest(object[], int32) ret }

  // ---- builtin: rawget(t, k) ----
  .method public hidebysig static object[] B_rawget(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) castclass Lua.Table
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32)
    callvirt instance object Lua.Table::Get(object) call object[] Lua.RT::One(object) ret }

  // ---- builtin: rawset(t, k, v) -> t ----
  .method public hidebysig static object[] B_rawset(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (class Lua.Table t)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) castclass Lua.Table stloc.0
    ldloc.0 ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32)
    ldarg.1 ldc.i4.2 call object Lua.RT::Arg(object[], int32)
    callvirt instance void Lua.Table::Set(object, object)
    ldloc.0 call object[] Lua.RT::One(object) ret }

  // ---- builtin: rawequal(a, b) ----
  .method public hidebysig static object[] B_rawequal(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32)
    call bool Lua.RT::EqRaw(object, object) box [System.Runtime]System.Boolean call object[] Lua.RT::One(object) ret }

  // ---- builtin: rawlen(v) — bypasses __len ----
  .method public hidebysig static object[] B_rawlen(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (object v)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) stloc.0
    ldloc.0 isinst [System.Runtime]System.String brfalse.s nottstr
    ldloc.0 castclass [System.Runtime]System.String callvirt instance int32 [System.Runtime]System.String::get_Length()
    conv.r8 box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret
  nottstr:
    ldloc.0 isinst Lua.Table brtrue.s istab
    ldstr "table or string expected" newobj instance void Lua.LuaError::.ctor(object) throw
  istab:
    ldloc.0 castclass Lua.Table call int32 Lua.RT::Len2(class Lua.Table)
    conv.r8 box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  // ---- builtin: unpack / table.unpack(t [,i [,j]]) ----
  .method public hidebysig static object[] B_unpack(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (class Lua.Table t, int32 i, int32 j, int32 k, object[] r, object jv, int64 cnt)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) castclass Lua.Table stloc.0
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) dup brtrue.s hasI
    pop ldc.i4.1 br.s setI
  hasI:
    call float64 Lua.RT::ToNum(object) conv.i4
  setI:
    stloc.1
    ldarg.1 ldc.i4.2 call object Lua.RT::Arg(object[], int32) stloc.s 5
    ldloc.s 5 brtrue.s hasJ
    ldloc.0 call int32 Lua.RT::Len2(class Lua.Table) stloc.2 br.s build
  hasJ:
    ldloc.s 5 call float64 Lua.RT::ToNum(object) conv.i4 stloc.2
  build:
    // count = j - i + 1 in 64-bit to avoid overflow
    ldloc.2 conv.i8 ldloc.1 conv.i8 sub ldc.i4.1 conv.i8 add stloc.s 6
    ldloc.s 6 ldc.i4.0 conv.i8 bgt.s nonempty
    ldsfld object[] Lua.RT::EMPTY ret
  nonempty:
    // real Lua caps unpack by its stack limit (LUAI_MAXSTACK = 1M minus headroom)
    ldloc.s 6 ldc.i4 999900 conv.i8 ble.s sized
    ldstr "too many results to unpack" newobj instance void Lua.LuaError::.ctor(object) throw
  sized:
    ldloc.s 6 conv.i4 newarr [System.Runtime]System.Object stloc.s 4
    ldc.i4.0 stloc.3
  loop:
    ldloc.3 conv.i8 ldloc.s 6 bge.s done
    ldloc.s 4 ldloc.3
    ldloc.0 ldloc.1 conv.i8 ldloc.3 conv.i8 add conv.r8 box [System.Runtime]System.Double callvirt instance object Lua.Table::Get(object)
    stelem.ref
    ldloc.3 ldc.i4.1 add stloc.3 br.s loop
  done:
    ldloc.s 4 ret }

  // ---- table.sort(t [, comp]) ----
  .method public hidebysig static object[] T_sort(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (class Lua.Table t, int32 n, object[] arr, int32 i, class Lua.Cmp cmp)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) castclass Lua.Table stloc.0
    ldloc.0 call int32 Lua.RT::Len2(class Lua.Table) stloc.1
    ldloc.1 newarr [System.Runtime]System.Object stloc.2
    ldc.i4.0 stloc.3
  fill:
    ldloc.3 ldloc.1 bge.s filled
    ldloc.2 ldloc.3
    ldloc.0 ldloc.3 ldc.i4.1 add conv.r8 box [System.Runtime]System.Double callvirt instance object Lua.Table::Get(object)
    stelem.ref
    ldloc.3 ldc.i4.1 add stloc.3 br.s fill
  filled:
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) newobj instance void Lua.Cmp::.ctor(object) stloc.s 4
    // sorting calls back into Lua (the comparator) — mark a C boundary so a
    // yield from the comparator is forbidden, as in real Lua.
    call void [luabridge]LuaBridge.Engine::EnterC()
    .try
    {
      .try
      {
        ldloc.2 ldloc.s 4
        call void [System.Runtime]System.Array::Sort<object>(!!0[], class [System.Runtime]System.Collections.Generic.IComparer`1<!!0>)
        leave.s validate
      }
      catch [System.Runtime]System.InvalidOperationException
      {
        pop
        ldstr "invalid order function for sorting" newobj instance void Lua.LuaError::.ctor(object) throw
      }
    validate:
      // validate strict order (catches invalid comparators on small arrays too)
      ldc.i4.0 stloc.3
    vloop:
      ldloc.3 ldloc.1 ldc.i4.1 sub bge.s vdone
      ldloc.s 4
      ldloc.2 ldloc.3 ldc.i4.1 add ldelem.ref
      ldloc.2 ldloc.3 ldelem.ref
      callvirt instance int32 Lua.Cmp::Compare(object, object)
      ldc.i4.0 blt.s badorder
      ldloc.3 ldc.i4.1 add stloc.3 br.s vloop
    badorder:
      ldstr "invalid order function for sorting" newobj instance void Lua.LuaError::.ctor(object) throw
    vdone:
      leave.s afterC
    }
    finally
    {
      call void [luabridge]LuaBridge.Engine::LeaveC()
      endfinally
    }
  afterC:
    ldc.i4.0 stloc.3
  writeback:
    ldloc.3 ldloc.1 bge.s done
    ldloc.0 ldloc.3 ldc.i4.1 add conv.r8 box [System.Runtime]System.Double
    ldloc.2 ldloc.3 ldelem.ref
    callvirt instance void Lua.Table::Set(object, object)
    ldloc.3 ldc.i4.1 add stloc.3 br.s writeback
  done:
    ldsfld object[] Lua.RT::EMPTY ret }

  // ---- pattern-based string ops, delegated to embedded Lua-CSharp ----
  .method public hidebysig static object[] Sx_find(object[] u, object[] a) cil managed
  { .maxstack 8 ldstr "find"   ldarg.1 call object[] [luabridge]LuaBridge.Engine::StrCall(string, object[]) ret }
  .method public hidebysig static object[] Sx_match(object[] u, object[] a) cil managed
  { .maxstack 8 ldstr "match"  ldarg.1 call object[] [luabridge]LuaBridge.Engine::StrCall(string, object[]) ret }
  .method public hidebysig static object[] Sx_gmatch(object[] u, object[] a) cil managed
  { .maxstack 8 ldstr "gmatch" ldarg.1 call object[] [luabridge]LuaBridge.Engine::StrCall(string, object[]) ret }
  .method public hidebysig static object[] Sx_gsub(object[] u, object[] a) cil managed
  { .maxstack 8 ldstr "gsub"   ldarg.1 call object[] [luabridge]LuaBridge.Engine::StrCall(string, object[]) ret }
  // string.format: pure-C# printf (only %q/%a fall back to the interpreter)
  .method public hidebysig static object[] Sx_format(object[] u, object[] a) cil managed
  { .maxstack 8 ldarg.1 call object[] [luabridge]LuaBridge.Engine::Format(object[]) ret }

  // ---- string.find (plain substring only; patterns deferred) ----
  .method public hidebysig static object[] S_find(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (string s, string pat, int32 len, int32 ini, int32 idx, object[] r)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object) stloc.0
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object) stloc.1
    ldloc.0 callvirt instance int32 [System.Runtime]System.String::get_Length() stloc.2
    ldarg.1 ldc.i4.2 call object Lua.RT::Arg(object[], int32) dup brtrue.s hasInit
    pop ldc.i4.1 br.s setInit
  hasInit:
    call float64 Lua.RT::ToNum(object) conv.i4
  setInit:
    stloc.3
    ldloc.3 ldc.i4.0 bge.s posInit
    ldloc.2 ldloc.3 add ldc.i4.1 add stloc.3
  posInit:
    ldloc.3 ldc.i4.1 bge.s initOk
    ldc.i4.1 stloc.3
  initOk:
    ldloc.3 ldc.i4.1 sub ldloc.2 bgt nofind
    ldloc.0 ldloc.1 ldloc.3 ldc.i4.1 sub
    callvirt instance int32 [System.Runtime]System.String::IndexOf(string, int32)
    stloc.s 4
    ldloc.s 4 ldc.i4.m1 beq.s nofind
    ldc.i4.2 newarr [System.Runtime]System.Object stloc.s 5
    ldloc.s 5 ldc.i4.0 ldloc.s 4 ldc.i4.1 add conv.r8 box [System.Runtime]System.Double stelem.ref
    ldloc.s 5 ldc.i4.1 ldloc.s 4 ldloc.1 callvirt instance int32 [System.Runtime]System.String::get_Length() add conv.r8 box [System.Runtime]System.Double stelem.ref
    ldloc.s 5 ret
  nofind:
    ldnull call object[] Lua.RT::One(object) ret }

  // ---- builtin: table.pack(...) -> {..., n=count} ----
  .method public hidebysig static object[] T_pack(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (class Lua.Table t, int32 i, int32 n)
    newobj instance void Lua.Table::.ctor() stloc.0
    ldarg.1 ldlen conv.i4 stloc.2
    ldc.i4.0 stloc.1
  loop:
    ldloc.1 ldloc.2 bge.s done
    ldloc.0 ldloc.1 ldc.i4.1 add conv.r8 box [System.Runtime]System.Double
    ldarg.1 ldloc.1 ldelem.ref callvirt instance void Lua.Table::Set(object, object)
    ldloc.1 ldc.i4.1 add stloc.1 br.s loop
  done:
    ldloc.0 ldstr "n" ldloc.2 conv.r8 box [System.Runtime]System.Double callvirt instance void Lua.Table::Set(object, object)
    ldloc.0 call object[] Lua.RT::One(object) ret }

  // ============ load() bridge to the embedded Lua-CSharp interpreter ============
  // Single dispatch entry the C# bridge calls back into; keeps the bridge free of
  // any reference to our value types.
  // clone a closure with fresh nil upvalues (dump/load loses upvalue values but
  // keeps their names/structure); non-closures are returned unchanged.
  .method public hidebysig static object CloneFresh(object o) cil managed
  { .maxstack 8
    .locals init (class Lua.Closure c, class Lua.Closure nc, object[] nu, int32 i, int32 n)
    ldarg.0 isinst Lua.Closure stloc.0
    ldloc.0 brfalse.s cf_asis
    // only compiled closures (with named Cell upvalues) get a fresh-upvalue clone;
    // host-backed closures store a delegate in ups[0] and must not be touched.
    ldloc.0 ldfld object[] Lua.Closure::upnames brtrue.s cf_have
  cf_asis:
    ldarg.0 ret
  cf_have:
    ldloc.0 ldfld object[] Lua.Closure::ups ldlen conv.i4 stloc.s 4
    ldloc.s 4 newarr [System.Runtime]System.Object stloc.2
    ldc.i4.0 stloc.3
  cf_loop:
    ldloc.3 ldloc.s 4 bge.s cf_done
    ldloc.2 ldloc.3 ldnull newobj instance void Lua.Cell::.ctor(object) stelem.ref
    ldloc.3 ldc.i4.1 add stloc.3 br.s cf_loop
  cf_done:
    ldloc.0 ldfld class Lua.Func Lua.Closure::fn
    ldloc.2
    newobj instance void Lua.Closure::.ctor(class Lua.Func, object[]) stloc.1
    ldloc.1 ldloc.0 ldfld object[] Lua.Closure::upnames stfld object[] Lua.Closure::upnames
    ldloc.1 ret }

  .method public hidebysig static object[] HostDispatch(int32 op, object[] a) cil managed
  {
    .maxstack 8
    ldarg.0 ldc.i4.0 beq rawget
    ldarg.0 ldc.i4.1 beq rawset
    ldarg.0 ldc.i4.2 beq newtable
    ldarg.0 ldc.i4.3 beq iscallable
    ldarg.0 ldc.i4.4 beq docall
    ldarg.0 ldc.i4.5 beq makeclo
    ldarg.0 ldc.i4.6 beq istable
    ldarg.0 ldc.i4.7 beq tostr
    ldarg.0 ldc.i4.8 beq errval
    ldarg.0 ldc.i4.s 9 beq raise
    ldarg.0 ldc.i4.s 10 beq index
    ldarg.0 ldc.i4.s 11 beq cloneclo
    ldsfld object[] Lua.RT::EMPTY ret
  cloneclo:
    // op 11: clone a closure with fresh (nil) upvalues (string.dump/load reset)
    ldarg.1 ldc.i4.0 ldelem.ref call object Lua.RT::CloneFresh(object) call object[] Lua.RT::One(object) ret
  tostr:
    ldarg.1 ldc.i4.0 ldelem.ref call string Lua.RT::ToStr(object) call object[] Lua.RT::One(object) ret
  index:
    // op 10: metatable-aware index (a[0])[a[1]]
    ldarg.1 ldc.i4.0 ldelem.ref ldarg.1 ldc.i4.1 ldelem.ref
    call object Lua.RT::Index(object, object) call object[] Lua.RT::One(object) ret
  errval:
    // op 8: extract the Lua error value from a caught exception
    ldarg.1 ldc.i4.0 ldelem.ref isinst Lua.LuaError dup brtrue.s isle
    pop ldarg.1 ldc.i4.0 ldelem.ref isinst [System.Runtime]System.Exception dup brtrue.s isex
    pop ldnull call object[] Lua.RT::One(object) ret
  isex:
    callvirt instance string [System.Runtime]System.Exception::get_Message() call object[] Lua.RT::One(object) ret
  isle:
    ldfld object Lua.LuaError::errval call object[] Lua.RT::One(object) ret
  raise:
    // op 9: raise a Lua error carrying a[0]
    ldarg.1 ldc.i4.0 ldelem.ref newobj instance void Lua.LuaError::.ctor(object) throw
  rawget:
    ldarg.1 ldc.i4.0 ldelem.ref castclass Lua.Table
    ldarg.1 ldc.i4.1 ldelem.ref
    callvirt instance object Lua.Table::Get(object) call object[] Lua.RT::One(object) ret
  rawset:
    ldarg.1 ldc.i4.0 ldelem.ref castclass Lua.Table
    ldarg.1 ldc.i4.1 ldelem.ref
    ldarg.1 ldc.i4.2 ldelem.ref
    callvirt instance void Lua.Table::Set(object, object)
    ldsfld object[] Lua.RT::EMPTY ret
  newtable:
    newobj instance void Lua.Table::.ctor() call object[] Lua.RT::One(object) ret
  iscallable:
    ldarg.1 ldc.i4.0 ldelem.ref isinst Lua.Closure ldnull cgt.un
    box [System.Runtime]System.Boolean call object[] Lua.RT::One(object) ret
  istable:
    ldarg.1 ldc.i4.0 ldelem.ref isinst Lua.Table ldnull cgt.un
    box [System.Runtime]System.Boolean call object[] Lua.RT::One(object) ret
  docall:
    ldarg.1 ldc.i4.0 ldelem.ref
    ldarg.1 ldc.i4.1 call object[] Lua.RT::Rest(object[], int32)
    call object[] Lua.RT::Call(object, object[]) ret
  makeclo:
    ldnull ldftn object[] Lua.RT::BridgeTramp(object[], object[]) newobj instance void Lua.Func::.ctor(object, native int)
    ldc.i4.1 newarr [System.Runtime]System.Object dup ldc.i4.0 ldarg.1 ldc.i4.0 ldelem.ref stelem.ref
    newobj instance void Lua.Closure::.ctor(class Lua.Func, object[])
    call object[] Lua.RT::One(object) ret
  }

  // trampoline: a Lua.Func whose upvals[0] is a Func<object[],object[]> (the bridge body)
  .method public hidebysig static object[] BridgeTramp(object[] upvals, object[] args) cil managed
  {
    .maxstack 8
    ldarg.0 ldc.i4.0 ldelem.ref
    castclass class [System.Runtime]System.Func`2<object[],object[]>
    ldarg.1
    callvirt instance !1 class [System.Runtime]System.Func`2<object[],object[]>::Invoke(!0)
    ret
  }

  // load(chunk [, chunkname]) -> function | (nil, errmsg)
  .method public hidebysig static object[] B_load(object[] upvals, object[] args) cil managed
  {
    .maxstack 8
    // load(chunk [,name [,mode [,env]]]); chunk may be a string or a reader fn
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) isinst [System.Runtime]System.String
    ldarg.1 ldc.i4.2 call object Lua.RT::Arg(object[], int32) isinst [System.Runtime]System.String
    ldarg.1 ldc.i4.3 call object Lua.RT::Arg(object[], int32)
    ldarg.1 ldlen conv.i4 ldc.i4.3 cgt    // envGiven = (#args > 3)
    call object[] [luabridge]LuaBridge.Engine::LoadDispatch(object, string, string, object, bool)
    ret
  }

  // ---- generic-for iterators ----
  .method public hidebysig static object[] NextIter(object[] upvals, object[] args) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) castclass Lua.Table
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32)
    callvirt instance object[] Lua.Table::Next(object)
    ret }

  .method public hidebysig static object[] IpairsIter(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (class Lua.Table t, float64 ni, object v, object[] r)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) castclass Lua.Table stloc.0
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    ldc.r8 1.0 add stloc.1
    ldloc.0 ldloc.1 box [System.Runtime]System.Double callvirt instance object Lua.Table::Get(object) stloc.2
    ldloc.2 brtrue.s have
    ldc.i4.1 newarr [System.Runtime]System.Object ret
  have:
    ldc.i4.2 newarr [System.Runtime]System.Object stloc.3
    ldloc.3 ldc.i4.0 ldloc.1 box [System.Runtime]System.Double stelem.ref
    ldloc.3 ldc.i4.1 ldloc.2 stelem.ref
    ldloc.3 ret }

  .method public hidebysig static object[] B_pairs(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (object[] r, object t, object h)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) stloc.1
    // honor __pairs metamethod if present
    ldloc.1 ldstr "__pairs" call object Lua.RT::GetMeta(object, string) stloc.2
    ldloc.2 brfalse.s deflt
    ldloc.2 ldloc.1 call object[] Lua.RT::One(object) call object[] Lua.RT::Call(object, object[]) ret
  deflt:
    ldc.i4.3 newarr [System.Runtime]System.Object stloc.0
    ldloc.0 ldc.i4.0 ldsfld object Lua.RT::NextIterC stelem.ref
    ldloc.0 ldc.i4.1 ldloc.1 stelem.ref
    ldloc.0 ldc.i4.2 ldnull stelem.ref
    ldloc.0 ret }

  .method public hidebysig static object[] B_ipairs(object[] upvals, object[] args) cil managed
  { .maxstack 8
    .locals init (object[] r, object t, object h)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) stloc.1
    // honor __ipairs metamethod if present (Lua 5.2)
    ldloc.1 ldstr "__ipairs" call object Lua.RT::GetMeta(object, string) stloc.2
    ldloc.2 brfalse.s deflt
    ldloc.2 ldloc.1 call object[] Lua.RT::One(object) call object[] Lua.RT::Call(object, object[]) ret
  deflt:
    ldc.i4.3 newarr [System.Runtime]System.Object stloc.0
    ldloc.0 ldc.i4.0 ldsfld object Lua.RT::IPIter stelem.ref
    ldloc.0 ldc.i4.1 ldloc.1 stelem.ref
    ldloc.0 ldc.i4.2 ldc.r8 0.0 box [System.Runtime]System.Double stelem.ref
    ldloc.0 ret }

  // ======================= standard library =======================
  .method public hidebysig static object[] M_floor(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    call float64 [System.Runtime]System.Math::Floor(float64) box [System.Runtime]System.Double
    call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_ceil(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    call float64 [System.Runtime]System.Math::Ceiling(float64) box [System.Runtime]System.Double
    call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_abs(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    call float64 [System.Runtime]System.Math::Abs(float64) box [System.Runtime]System.Double
    call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_sqrt(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    call float64 [System.Runtime]System.Math::Sqrt(float64) box [System.Runtime]System.Double
    call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_sin(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    call float64 [System.Runtime]System.Math::Sin(float64) box [System.Runtime]System.Double
    call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_cos(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object)
    call float64 [System.Runtime]System.Math::Cos(float64) box [System.Runtime]System.Double
    call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_max(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (float64 best, int32 i, int32 n, float64 cur)
    ldarg.1 ldlen conv.i4 stloc.2
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) stloc.0
    ldc.i4.1 stloc.1
  loop:
    ldloc.1 ldloc.2 bge.s done
    ldarg.1 ldloc.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) stloc.3
    ldloc.3 ldloc.0 ble.s skip
    ldloc.3 stloc.0
  skip:
    ldloc.1 ldc.i4.1 add stloc.1 br.s loop
  done:
    ldloc.0 box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] M_min(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (float64 best, int32 i, int32 n, float64 cur)
    ldarg.1 ldlen conv.i4 stloc.2
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) stloc.0
    ldc.i4.1 stloc.1
  loop:
    ldloc.1 ldloc.2 bge.s done
    ldarg.1 ldloc.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) stloc.3
    ldloc.3 ldloc.0 bge.s skip
    ldloc.3 stloc.0
  skip:
    ldloc.1 ldc.i4.1 add stloc.1 br.s loop
  done:
    ldloc.0 box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] S_len(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object)
    callvirt instance int32 [System.Runtime]System.String::get_Length()
    conv.r8 box [System.Runtime]System.Double call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] S_upper(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object)
    callvirt instance string [System.Runtime]System.String::ToUpperInvariant()
    call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] S_lower(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object)
    callvirt instance string [System.Runtime]System.String::ToLowerInvariant()
    call object[] Lua.RT::One(object) ret }

  // s:sub(i, j) with 1-based and negative indices
  .method public hidebysig static object[] S_sub(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (string s, int32 len, int32 i, int32 j, object ja)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object) stloc.0
    ldloc.0 callvirt instance int32 [System.Runtime]System.String::get_Length() stloc.1
    // i (default 1)
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) dup brtrue.s hasI
    pop ldc.i4.1 br.s setI
  hasI:
    call float64 Lua.RT::ToNum(object) conv.i4
  setI:
    stloc.2
    // j (default -1 -> len)
    ldarg.1 ldc.i4.2 call object Lua.RT::Arg(object[], int32) stloc.s 4
    ldloc.s 4 brtrue.s hasJ
    ldloc.1 stloc.3 br.s adjI
  hasJ:
    ldloc.s 4 call float64 Lua.RT::ToNum(object) conv.i4 stloc.3
  adjI:
    // negative i
    ldloc.2 ldc.i4.0 bge.s posI
    ldloc.1 ldloc.2 add ldc.i4.1 add stloc.2
  posI:
    ldloc.2 ldc.i4.1 bge.s clampJ
    ldc.i4.1 stloc.2
  clampJ:
    ldloc.3 ldc.i4.0 bge.s posJ
    ldloc.1 ldloc.3 add ldc.i4.1 add stloc.3
  posJ:
    ldloc.3 ldloc.1 ble.s ok
    ldloc.1 stloc.3
  ok:
    ldloc.2 ldloc.3 ble.s good
    ldstr "" call object[] Lua.RT::One(object) ret
  good:
    ldloc.0 ldloc.2 ldc.i4.1 sub ldloc.3 ldloc.2 sub ldc.i4.1 add
    callvirt instance string [System.Runtime]System.String::Substring(int32, int32)
    call object[] Lua.RT::One(object) ret }

  // string.rep(s, n [, sep]) with size guard
  .method public hidebysig static object[] S_rep(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (string s, int32 n, int32 i, class [System.Runtime]System.Text.StringBuilder sb,
                  string sep, int64 total)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object) stloc.0
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) conv.i4 stloc.1
    ldarg.1 ldc.i4.2 call object Lua.RT::Arg(object[], int32) dup brtrue.s hasSep
    pop ldstr "" br.s setSep
  hasSep:
    call string Lua.RT::ToStr(object)
  setSep:
    stloc.s 4
    ldloc.1 ldc.i4.0 bgt.s nonempty
    ldstr "" call object[] Lua.RT::One(object) ret
  nonempty:
    // total = (long)n*len(s) + (long)(n-1)*len(sep)
    ldloc.1 conv.i8 ldloc.0 callvirt instance int32 [System.Runtime]System.String::get_Length() conv.i8 mul
    ldloc.1 ldc.i4.1 sub conv.i8 ldloc.s 4 callvirt instance int32 [System.Runtime]System.String::get_Length() conv.i8 mul
    add stloc.s 5
    ldloc.s 5 ldc.i4 100000000 conv.i8 ble.s sized
    ldstr "resulting string too large" newobj instance void Lua.LuaError::.ctor(object) throw
  sized:
    newobj instance void [System.Runtime]System.Text.StringBuilder::.ctor() stloc.3
    ldc.i4.0 stloc.2
  loop:
    ldloc.2 ldloc.1 bge.s done
    ldloc.2 ldc.i4.0 ble.s noSep
    ldloc.3 ldloc.s 4 callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(string) pop
  noSep:
    ldloc.3 ldloc.0 callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(string) pop
    ldloc.2 ldc.i4.1 add stloc.2 br.s loop
  done:
    ldloc.3 callvirt instance string [System.Runtime]System.Object::ToString() call object[] Lua.RT::One(object) ret }

  // string.byte(s [, i [, j]]) -> multiple byte values, with negative indices
  .method public hidebysig static object[] S_byte(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (string s, int32 len, int32 i, int32 j, int32 cnt, object[] r, int32 k)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object) stloc.0
    ldloc.0 callvirt instance int32 [System.Runtime]System.String::get_Length() stloc.1
    // i default 1
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) dup brtrue.s hasI
    pop ldc.i4.1 br.s setI
  hasI:
    call float64 Lua.RT::ToNum(object) conv.i4
  setI:
    stloc.2
    // j default i
    ldarg.1 ldc.i4.2 call object Lua.RT::Arg(object[], int32) dup brtrue.s hasJ
    pop ldloc.2 br.s setJ
  hasJ:
    call float64 Lua.RT::ToNum(object) conv.i4
  setJ:
    stloc.3
    // negatives count from end
    ldloc.2 ldc.i4.0 bge.s ipos
    ldloc.1 ldloc.2 add ldc.i4.1 add stloc.2
  ipos:
    ldloc.3 ldc.i4.0 bge.s jpos
    ldloc.1 ldloc.3 add ldc.i4.1 add stloc.3
  jpos:
    ldloc.2 ldc.i4.1 bge.s iok
    ldc.i4.1 stloc.2
  iok:
    ldloc.3 ldloc.1 ble.s jok
    ldloc.1 stloc.3
  jok:
    ldloc.2 ldloc.3 ble.s nonempty
    ldsfld object[] Lua.RT::EMPTY ret
  nonempty:
    ldloc.3 ldloc.2 sub ldc.i4.1 add stloc.s 4
    ldloc.s 4 newarr [System.Runtime]System.Object stloc.s 5
    ldc.i4.0 stloc.s 6
  loop:
    ldloc.s 6 ldloc.s 4 bge.s done
    ldloc.s 5 ldloc.s 6
    ldloc.0 ldloc.2 ldc.i4.1 sub ldloc.s 6 add callvirt instance char [System.Runtime]System.String::get_Chars(int32)
    conv.r8 box [System.Runtime]System.Double stelem.ref
    ldloc.s 6 ldc.i4.1 add stloc.s 6 br.s loop
  done:
    ldloc.s 5 ret }

  .method public hidebysig static object[] S_char(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (int32 i, int32 n, class [System.Runtime]System.Text.StringBuilder sb)
    ldarg.1 ldlen conv.i4 stloc.1
    newobj instance void [System.Runtime]System.Text.StringBuilder::.ctor() stloc.2
    ldc.i4.0 stloc.0
  loop:
    ldloc.0 ldloc.1 bge.s done
    ldloc.2
    ldarg.1 ldloc.0 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) conv.u2
    callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(char) pop
    ldloc.0 ldc.i4.1 add stloc.0 br.s loop
  done:
    ldloc.2 callvirt instance string [System.Runtime]System.Object::ToString() call object[] Lua.RT::One(object) ret }

  // minimal string.format: %d %i %s %f %g %x %X %c %% (no width/precision)
  .method public hidebysig static object[] S_format(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (string fmt, class [System.Runtime]System.Text.StringBuilder sb,
                  int32 i, int32 len, int32 argi, char c, object av, int64 hv)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object) stloc.0
    ldloc.0 callvirt instance int32 [System.Runtime]System.String::get_Length() stloc.3
    newobj instance void [System.Runtime]System.Text.StringBuilder::.ctor() stloc.1
    ldc.i4.0 stloc.2
    ldc.i4.1 stloc.s 4      // first format arg index
  loop:
    ldloc.2 ldloc.3 bge done
    ldloc.0 ldloc.2 callvirt instance char [System.Runtime]System.String::get_Chars(int32) stloc.s 5
    ldloc.s 5 ldc.i4.s 37 beq.s spec      // '%'
    ldloc.1 ldloc.s 5 callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(char) pop
    ldloc.2 ldc.i4.1 add stloc.2 br loop
  spec:
    ldloc.2 ldc.i4.1 add stloc.2
    ldloc.2 ldloc.3 bge done
    ldloc.0 ldloc.2 callvirt instance char [System.Runtime]System.String::get_Chars(int32) stloc.s 5
    // '%%'
    ldloc.s 5 ldc.i4.s 37 bne.un notpct
    ldloc.1 ldc.i4.s 37 callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(char) pop
    br adv
  notpct:
    // fetch next arg
    ldarg.1 ldloc.s 4 call object Lua.RT::Arg(object[], int32) stloc.s 6
    ldloc.s 4 ldc.i4.1 add stloc.s 4
    ldloc.s 5 ldc.i4.s 115 beq asStr      // 's'
    ldloc.s 5 ldc.i4.s 100 beq asInt      // 'd'
    ldloc.s 5 ldc.i4.s 105 beq asInt      // 'i'
    ldloc.s 5 ldc.i4.s 120 beq asHex      // 'x'
    ldloc.s 5 ldc.i4.s 88  beq asHex      // 'X'
    ldloc.s 5 ldc.i4.s 102 beq asFloat    // 'f'
    ldloc.s 5 ldc.i4.s 103 beq asFloat    // 'g'
    ldloc.s 5 ldc.i4.s 113 beq asQ        // 'q'
    // unknown: emit as-is
    ldloc.1 ldloc.s 5 callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(char) pop
    br adv
  asStr:
    ldloc.1 ldloc.s 6 call string Lua.RT::ToStr(object) callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(string) pop
    br adv
  asInt:
    ldloc.1 ldloc.s 6 call float64 Lua.RT::ToNum(object) conv.i8
    box [System.Runtime]System.Int64 callvirt instance string [System.Runtime]System.Object::ToString()
    callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(string) pop
    br adv
  asHex:
    ldloc.s 6 call float64 Lua.RT::ToNum(object) conv.i8 stloc.s 7
    ldloc.1
    ldloca.s 7 ldstr "x" call instance string [System.Runtime]System.Int64::ToString(string)
    callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(string) pop
    br adv
  asFloat:
    ldloc.1 ldloc.s 6 call string Lua.RT::ToStr(object) callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(string) pop
    br adv
  asQ:
    ldloc.1 ldloc.s 6 call string Lua.RT::ToStr(object) call string Lua.RT::Quote(string) callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(string) pop
    br adv
  adv:
    ldloc.2 ldc.i4.1 add stloc.2 br loop
  done:
    ldloc.1 callvirt instance string [System.Runtime]System.Object::ToString() call object[] Lua.RT::One(object) ret }

  // produce a Lua-readable quoted string literal (for string.format %q)
  .method public hidebysig static string Quote(string s) cil managed
  { .maxstack 8
    .locals init (class [System.Runtime]System.Text.StringBuilder sb, int32 i, int32 n, char c)
    newobj instance void [System.Runtime]System.Text.StringBuilder::.ctor() stloc.0
    ldloc.0 ldc.i4.s 34 callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(char) pop
    ldarg.0 callvirt instance int32 [System.Runtime]System.String::get_Length() stloc.2
    ldc.i4.0 stloc.1
  loop:
    ldloc.1 ldloc.2 bge.s done
    ldarg.0 ldloc.1 callvirt instance char [System.Runtime]System.String::get_Chars(int32) stloc.3
    ldloc.3 ldc.i4.s 34 beq.s esc1     // '"'
    ldloc.3 ldc.i4.s 92 beq.s esc1     // '\'
    ldloc.3 ldc.i4.s 32 blt.s ctrl     // control char < 32
    ldloc.3 ldc.i4.s 127 beq.s ctrl
    ldloc.0 ldloc.3 callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(char) pop
    br.s next
  esc1:
    ldloc.0 ldc.i4.s 92 callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(char) pop
    ldloc.0 ldloc.3 callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(char) pop
    br.s next
  ctrl:
    ldloc.0 ldc.i4.s 92 callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(char) pop
    ldloc.0
    ldloc.3 conv.i4 box [System.Runtime]System.Int32 callvirt instance string [System.Runtime]System.Object::ToString()
    ldc.i4.3 ldc.i4.s 48 callvirt instance string [System.Runtime]System.String::PadLeft(int32, char)
    callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(string) pop
    br.s next
  next:
    ldloc.1 ldc.i4.1 add stloc.1 br.s loop
  done:
    ldloc.0 ldc.i4.s 34 callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(char) pop
    ldloc.0 callvirt instance string [System.Runtime]System.Object::ToString() ret }

  .method public hidebysig static object[] T_insert(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (class Lua.Table t, int32 n, int32 pos, object v, int32 k)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) castclass Lua.Table stloc.0
    ldloc.0 call int32 Lua.RT::Len2(class Lua.Table) stloc.1
    ldarg.1 ldlen conv.i4 ldc.i4.3 bge.s threeArg
    // two args: append
    ldloc.0 ldloc.1 ldc.i4.1 add conv.r8 box [System.Runtime]System.Double
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32)
    callvirt instance void Lua.Table::Set(object, object)
    ldsfld object[] Lua.RT::EMPTY ret
  threeArg:
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call float64 Lua.RT::ToNum(object) conv.i4 stloc.2
    // validate position: 1 <= pos <= #t+1
    ldloc.2 ldc.i4.1 blt.s posbad
    ldloc.2 ldloc.1 ldc.i4.1 add bgt.s posbad
    br.s posok
  posbad:
    ldstr "bad argument #2 to 'insert' (position out of bounds)" newobj instance void Lua.LuaError::.ctor(object) throw
  posok:
    ldarg.1 ldc.i4.2 call object Lua.RT::Arg(object[], int32) stloc.3
    // shift up: for k=n down to pos: t[k+1]=t[k]
    ldloc.1 stloc.s 4
  shift:
    ldloc.s 4 ldloc.2 blt.s ins
    ldloc.0 ldloc.s 4 ldc.i4.1 add conv.r8 box [System.Runtime]System.Double
    ldloc.0 ldloc.s 4 conv.r8 box [System.Runtime]System.Double callvirt instance object Lua.Table::Get(object)
    callvirt instance void Lua.Table::Set(object, object)
    ldloc.s 4 ldc.i4.1 sub stloc.s 4 br.s shift
  ins:
    ldloc.0 ldloc.2 conv.r8 box [System.Runtime]System.Double ldloc.3 callvirt instance void Lua.Table::Set(object, object)
    ldsfld object[] Lua.RT::EMPTY ret }

  .method public hidebysig static object[] T_remove(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (class Lua.Table t, int32 n, int32 pos, object v, int32 k)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) castclass Lua.Table stloc.0
    ldloc.0 call int32 Lua.RT::Len2(class Lua.Table) stloc.1
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) dup brtrue.s hasPos
    pop ldloc.1 br.s setPos
  hasPos:
    call float64 Lua.RT::ToNum(object) conv.i4
  setPos:
    stloc.2
    // validate: when pos != #t, require 1 <= pos <= #t+1
    ldloc.2 ldloc.1 beq.s posok
    ldloc.2 ldc.i4.1 blt.s posbad
    ldloc.2 ldloc.1 ldc.i4.1 add bgt.s posbad
    br.s posok
  posbad:
    ldstr "bad argument #1 to 'remove' (position out of bounds)" newobj instance void Lua.LuaError::.ctor(object) throw
  posok:
    ldloc.1 ldc.i4.0 bne.un.s nonEmpty
    ldnull call object[] Lua.RT::One(object) ret
  nonEmpty:
    ldloc.0 ldloc.2 conv.r8 box [System.Runtime]System.Double callvirt instance object Lua.Table::Get(object) stloc.3
    ldloc.2 stloc.s 4
  shift:
    ldloc.s 4 ldloc.1 bge.s tail
    ldloc.0 ldloc.s 4 conv.r8 box [System.Runtime]System.Double
    ldloc.0 ldloc.s 4 ldc.i4.1 add conv.r8 box [System.Runtime]System.Double callvirt instance object Lua.Table::Get(object)
    callvirt instance void Lua.Table::Set(object, object)
    ldloc.s 4 ldc.i4.1 add stloc.s 4 br.s shift
  tail:
    ldloc.0 ldloc.s 4 conv.r8 box [System.Runtime]System.Double ldnull callvirt instance void Lua.Table::Set(object, object)
    ldloc.3 call object[] Lua.RT::One(object) ret }

  // table.concat(t [, sep [, i [, j]]])
  .method public hidebysig static object[] T_concat(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (class Lua.Table t, string sep, int32 i, int32 j,
                  int64 cnt, int64 ofs, class [System.Runtime]System.Text.StringBuilder sb)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) castclass Lua.Table stloc.0
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) dup brtrue.s hasSep
    pop ldstr "" br.s setSep
  hasSep:
    call string Lua.RT::ToStr(object)
  setSep:
    stloc.1
    // i default 1
    ldarg.1 ldc.i4.2 call object Lua.RT::Arg(object[], int32) dup brtrue.s hasI
    pop ldc.i4.1 br.s setI
  hasI:
    call float64 Lua.RT::ToNum(object) conv.i4
  setI:
    stloc.2
    // j default #t
    ldarg.1 ldc.i4.3 call object Lua.RT::Arg(object[], int32) dup brtrue.s hasJ
    pop ldloc.0 call int32 Lua.RT::Len2(class Lua.Table) br.s setJ
  hasJ:
    call float64 Lua.RT::ToNum(object) conv.i4
  setJ:
    stloc.3
    ldloc.3 conv.i8 ldloc.2 conv.i8 sub ldc.i4.1 conv.i8 add stloc.s 4
    newobj instance void [System.Runtime]System.Text.StringBuilder::.ctor() stloc.s 6
    ldloc.s 4 ldc.i4.0 conv.i8 bgt.s nonempty
    ldstr "" call object[] Lua.RT::One(object) ret
  nonempty:
    ldc.i4.0 conv.i8 stloc.s 5
  loop:
    ldloc.s 5 ldloc.s 4 bge.s done
    ldloc.s 5 ldc.i4.0 conv.i8 ble.s noSep
    ldloc.s 6 ldloc.1 callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(string) pop
  noSep:
    ldloc.s 6
    ldloc.0 ldloc.2 conv.i8 ldloc.s 5 add conv.r8 box [System.Runtime]System.Double callvirt instance object Lua.Table::Get(object)
    dup isinst [System.Runtime]System.String brtrue.s okv
    dup isinst [System.Runtime]System.Double brtrue.s okv
    pop ldstr "invalid value (in table) for 'concat'" newobj instance void Lua.LuaError::.ctor(object) throw
  okv:
    call string Lua.RT::ToStr(object)
    callvirt instance class [System.Runtime]System.Text.StringBuilder [System.Runtime]System.Text.StringBuilder::Append(string) pop
    ldloc.s 5 ldc.i4.1 conv.i8 add stloc.s 5 br.s loop
  done:
    ldloc.s 6 callvirt instance string [System.Runtime]System.Object::ToString() call object[] Lua.RT::One(object) ret }

  // table length as int32 (border)
  // O(log n) table border (Lua's unbound_search): double to bracket a nil, then
  // binary-search. Get is O(1), so this keeps `#t` and `t[#t+1]=v` loops fast
  // (the old linear scan made appends O(n^2)).
  .method public hidebysig static int32 Len2(class Lua.Table t) cil managed
  { .maxstack 8
    .locals init (int32 i, int32 j, int32 m)
    // t[1] == nil -> border 0
    ldarg.0 ldc.i4.1 conv.r8 box [System.Runtime]System.Double callvirt instance object Lua.Table::Get(object)
    brtrue.s nonempty
    ldc.i4.0 ret
  nonempty:
    ldc.i4.1 stloc.0
    ldc.i4.2 stloc.1
  dbl:
    ldarg.0 ldloc.1 conv.r8 box [System.Runtime]System.Double callvirt instance object Lua.Table::Get(object)
    brfalse.s bin
    ldloc.1 stloc.0
    ldloc.1 ldc.i4 0x3FFFFFFF bgt.s lin
    ldloc.1 ldc.i4.2 mul stloc.1
    br.s dbl
  lin:
    // pathological huge/sparse case: fall back to a linear walk from i
    ldarg.0 ldloc.0 ldc.i4.1 add conv.r8 box [System.Runtime]System.Double callvirt instance object Lua.Table::Get(object)
    brfalse.s lindone
    ldloc.0 ldc.i4.1 add stloc.0 br.s lin
  lindone:
    ldloc.0 ret
  bin:
    // invariant: t[i] != nil, t[j] == nil, i < j
    ldloc.1 ldloc.0 sub ldc.i4.1 ble.s bindone
    ldloc.0 ldloc.1 add ldc.i4.2 div stloc.2
    ldarg.0 ldloc.2 conv.r8 box [System.Runtime]System.Double callvirt instance object Lua.Table::Get(object)
    brfalse.s mnil
    ldloc.2 stloc.0 br.s bin
  mnil:
    ldloc.2 stloc.1 br.s bin
  bindone:
    ldloc.0 ret }

  // ---- io library (file handles via the C# bridge) ----
  .method public hidebysig static object[] IO_open(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object)
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) dup brtrue.s hm
    pop ldnull br.s cm
  hm:
    call string Lua.RT::ToStr(object)
  cm:
    call object[] [luabridge]LuaBridge.Engine::IoOpen(string, string) ret }

  .method public hidebysig static object[] IO_write(object[] u, object[] a) cil managed
  { .maxstack 8 ldarg.1 call object[] [luabridge]LuaBridge.Engine::IoWrite(object[]) ret }

  .method public hidebysig static object[] IO_read(object[] u, object[] a) cil managed
  { .maxstack 8 ldarg.1 call object[] [luabridge]LuaBridge.Engine::IoRead(object[]) ret }

  .method public hidebysig static object[] IO_close(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) dup brtrue.s have
    pop ldnull call object [luabridge]LuaBridge.Engine::IoOutput(object)
  have:
    call object[] [luabridge]LuaBridge.Engine::IoClose(object) ret }

  .method public hidebysig static object[] IO_output(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    call object [luabridge]LuaBridge.Engine::IoOutput(object) call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] IO_input(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    call object [luabridge]LuaBridge.Engine::IoInput(object) call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] IO_lines(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    ldarg.1 ldc.i4.1 call object[] Lua.RT::Rest(object[], int32)
    ldc.i4.1 call object [luabridge]LuaBridge.Engine::IoLines(object, object[], bool)
    call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] IO_type(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    call string [luabridge]LuaBridge.Engine::IoType(object) call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] IO_flush(object[] u, object[] a) cil managed
  { .maxstack 8 call void [luabridge]LuaBridge.Engine::IoFlush() ldsfld object[] Lua.RT::EMPTY ret }

  .method public hidebysig static object[] IO_tmpfile(object[] u, object[] a) cil managed
  { .maxstack 8 call object[] [luabridge]LuaBridge.Engine::IoTmpfile() ret }

  .method public hidebysig static object[] IO_popen(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object)
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) isinst [System.Runtime]System.String
    call object[] [luabridge]LuaBridge.Engine::IoPopen(string, string) ret }

  // ---- file handle methods (self = a LuaFile) ----
  .method public hidebysig static object[] F_write(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    ldarg.1 ldc.i4.1 call object[] Lua.RT::Rest(object[], int32)
    call object[] [luabridge]LuaBridge.Engine::IoWriteFile(object, object[]) ret }

  .method public hidebysig static object[] F_read(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    ldarg.1 ldc.i4.1 call object[] Lua.RT::Rest(object[], int32)
    call object[] [luabridge]LuaBridge.Engine::IoReadFile(object, object[]) ret }

  .method public hidebysig static object[] F_close(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    call object[] [luabridge]LuaBridge.Engine::IoClose(object) ret }

  .method public hidebysig static object[] F_lines(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    ldarg.1 ldc.i4.1 call object[] Lua.RT::Rest(object[], int32)
    ldc.i4.0 call object [luabridge]LuaBridge.Engine::IoLines(object, object[], bool)
    call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] F_flush(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    call object[] [luabridge]LuaBridge.Engine::FileFlush(object) ret }

  .method public hidebysig static object[] F_setvbuf(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object)
    call object[] [luabridge]LuaBridge.Engine::FileSetvbuf(object, string) ret }

  .method public hidebysig static object[] F_seek(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32)
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) dup brtrue.s hw
    pop ldstr "cur" br.s sw
  hw:
    call string Lua.RT::ToStr(object)
  sw:
    ldarg.1 ldc.i4.2 call object Lua.RT::Arg(object[], int32) dup brtrue.s ho
    pop ldc.r8 0.0 br.s so
  ho:
    call float64 Lua.RT::ToNum(object)
  so:
    call object[] [luabridge]LuaBridge.Engine::FileSeek(object, string, float64) ret }

  // ---- os file ops ----
  .method public hidebysig static object[] OS_tmpname(object[] u, object[] a) cil managed
  { .maxstack 8 call string [luabridge]LuaBridge.Engine::OsTmpname() call object[] Lua.RT::One(object) ret }

  .method public hidebysig static object[] OS_remove(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object)
    call object[] [luabridge]LuaBridge.Engine::OsRemove(string) ret }

  .method public hidebysig static object[] OS_rename(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object)
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object)
    call object[] [luabridge]LuaBridge.Engine::OsRename(string, string) ret }

  // ---- dofile / loadfile ----
  .method public hidebysig static object[] B_dofile(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object)
    call object[] [luabridge]LuaBridge.Engine::DoFile(string) ret }

  .method public hidebysig static object[] B_loadfile(object[] u, object[] a) cil managed
  { .maxstack 8
    // loadfile(name [,mode [,env]])
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) call string Lua.RT::ToStr(object)
    ldarg.1 ldc.i4.1 call object Lua.RT::Arg(object[], int32) isinst [System.Runtime]System.String
    ldarg.1 ldc.i4.2 call object Lua.RT::Arg(object[], int32)
    ldarg.1 ldlen conv.i4 ldc.i4.2 cgt    // envGiven = (#args > 2)
    call object[] [luabridge]LuaBridge.Engine::LoadFileMode(string, string, object, bool) ret }

  // string.dump(f [,strip]) -> opaque binary handle (in-process; see Engine).
  // C-side builtins cannot be dumped (matches Lua).
  .method public hidebysig static object[] B_dump(object[] u, object[] a) cil managed
  { .maxstack 8
    .locals init (object fn)
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) stloc.0
    ldloc.0 isinst Lua.Closure
    dup brtrue.s chkbuiltin
    pop br.s dodump
  chkbuiltin:
    ldfld bool Lua.Closure::builtin brfalse.s dodump
    ldstr "unable to dump given function" newobj instance void Lua.LuaError::.ctor(object) throw
  dodump:
    ldloc.0 call string [luabridge]LuaBridge.Engine::DumpFunc(object)
    call object[] Lua.RT::One(object) ret }

  // os.setlocale([locale [, category]]) -> the locale name (always "C" here)
  .method public hidebysig static object[] OS_setlocale(object[] u, object[] a) cil managed
  { .maxstack 8 ldstr "C" call object[] Lua.RT::One(object) ret }

  // ---- utf8 library (pure C#) ----
  .method public hidebysig static object[] U_char(object[] u, object[] a) cil managed
  { .maxstack 8 ldarg.1 call object[] [luabridge]LuaBridge.Engine::Utf8Char(object[]) ret }
  .method public hidebysig static object[] U_codepoint(object[] u, object[] a) cil managed
  { .maxstack 8 ldarg.1 call object[] [luabridge]LuaBridge.Engine::Utf8Codepoint(object[]) ret }
  .method public hidebysig static object[] U_len(object[] u, object[] a) cil managed
  { .maxstack 8 ldarg.1 call object[] [luabridge]LuaBridge.Engine::Utf8Len(object[]) ret }
  .method public hidebysig static object[] U_offset(object[] u, object[] a) cil managed
  { .maxstack 8 ldarg.1 call object[] [luabridge]LuaBridge.Engine::Utf8Offset(object[]) ret }
  .method public hidebysig static object[] U_codes(object[] u, object[] a) cil managed
  { .maxstack 8 ldarg.1 call object[] [luabridge]LuaBridge.Engine::Utf8Codes(object[]) ret }

  // os.execute([cmd]) -> true (shell present) | (ok, "exit", code)
  .method public hidebysig static object[] OS_execute(object[] u, object[] a) cil managed
  { .maxstack 8
    ldarg.1 ldc.i4.0 call object Lua.RT::Arg(object[], int32) dup brtrue.s hc
    pop ldnull br.s cc
  hc:
    call string Lua.RT::ToStr(object)
  cc:
    call object[] [luabridge]LuaBridge.Engine::OsExecute(string) ret }
}
// =================== end Lua runtime support ===================
"""
