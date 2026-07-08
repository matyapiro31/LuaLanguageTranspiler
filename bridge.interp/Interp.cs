using System;
using System.Threading.Tasks;
using Lua;
using Lua.Runtime;
using Lua.Standard;

namespace LuaBridge
{
    // The optional interpreter layer (references Lua-CSharp). Deployed only in
    // debug builds; it registers load() and string-pattern hooks into the pure
    // Engine. A release build omits this assembly (and Lua.dll) entirely.
    public static class Interp
    {
        static LuaState st;
        static readonly object[] EMPTY = Array.Empty<object>();

        // host closure (what Lua code holds) -> the underlying Lua-CSharp closure,
        // so debug.getupvalue/setupvalue/getinfo(source) can introspect it.
        static readonly System.Runtime.CompilerServices.ConditionalWeakTable<object, LuaClosure> _hostToClosure
            = new System.Runtime.CompilerServices.ConditionalWeakTable<object, LuaClosure>();

        public static void Register()
        {
            Engine.LoadImpl = LoadBody;
            Engine.LoadEnvImpl = LoadBodyEnv;
            Engine.GetUpvalueImpl = GetUpvalue;
            Engine.SetUpvalueImpl = SetUpvalue;
            Engine.FuncSourceImpl = FuncSource;
            // string patterns are handled purely in C# (Engine.StrCall); no hook needed
        }

        // wrap a loaded Lua-CSharp closure as a host closure and remember the link
        static object[] WrapClosure(LuaFunction clo)
        {
            var s = St();
            Func<object[], object[]> body = (args) =>
            {
                var stack = s.Stack;
                for (int i = 0; i < args.Length; i++) stack.Push(ToLua(args[i]));
                int n;
                try { n = s.RunAsync(clo, args.Length).GetAwaiter().GetResult(); }
                catch (LuaRuntimeException ex)
                {
                    // surface the raw Lua error value (a string with position info,
                    // nil, a table, …) instead of the wrapped ".Message" text, so
                    // pcall/error round-trips faithfully. Host op 9 raises it.
                    Engine.Host(9, new object[] { FromLua(ex.ErrorObject) });
                    throw;   // unreachable
                }
                var sv = s.GetStackValues();
                var outp = new object[n];
                for (int i = 0; i < n; i++) outp[i] = FromLua(sv[sv.Length - n + i]);
                return outp;
            };
            var c = Engine.Host(5, new object[] { body });
            object host = c.Length > 0 ? c[0] : null;
            if (host != null && clo is LuaClosure lc) _hostToClosure.AddOrUpdate(host, lc);
            return new object[] { host };
        }

        static LuaClosure ClosureOf(object f)
            => f != null && _hostToClosure.TryGetValue(f, out var lc) ? lc : null;

        // debug.getupvalue(f, n) -> (name, value) | nil
        static object[] GetUpvalue(object f, int n)
        {
            var lc = ClosureOf(f);
            if (lc == null) return EMPTY;
            var ups = lc.UpValues;
            if (n < 1 || n > ups.Length) return EMPTY;
            var infos = lc.Proto.UpValues;
            string name = n - 1 < infos.Length ? infos[n - 1].Name.ToString() : "";
            return new object[] { name, FromLua(ups[n - 1].GetValue()) };
        }

        // debug.setupvalue(f, n, v) -> name | nil
        static object[] SetUpvalue(object f, int n, object v)
        {
            var lc = ClosureOf(f);
            if (lc == null) return EMPTY;
            var ups = lc.UpValues;
            if (n < 1 || n > ups.Length) return EMPTY;
            var infos = lc.Proto.UpValues;
            string name = n - 1 < infos.Length ? infos[n - 1].Name.ToString() : "";
            ups[n - 1].SetValue(ToLua(v));
            return new object[] { name };
        }

        // source (chunk name) of an interpreter-loaded function, or null
        static string FuncSource(object f)
        {
            var lc = ClosureOf(f);
            return lc?.Proto.ChunkName;
        }

        static LuaState St()
        {
            if (st != null) return st;
            var s = LuaState.Create();
            s.OpenStandardLibraries();
            // missing globals route to the host's global table (shared state)
            var mt = new LuaTable();
            // Globals live in the host table (single source of truth, so compiled
            // code and the interpreter always agree). Interpreter-origin functions
            // and tables are boxed (InterpBox) on the way out and unboxed on the way
            // in, so they keep native identity (upvalues, #, calls without a proxy
            // round-trip) while still being stored host-side.
            mt["__index"] = new LuaValue(new LuaFunction("g_index", (ctx, ct) =>
            {
                var key = FromLua(ctx.GetArgument(1));
                var v = Engine.Host(0, new object[] { Engine.GlobalTable, key });
                object hv = v.Length > 0 ? v[0] : null;
                // bind the global's name onto a callable so interp call sites
                // track it for debug.getinfo(level, "n")
                if (hv != null && !(hv is InterpBox) && key is string ks && HostBool(3, hv))
                    return new ValueTask<int>(ctx.Return(FuncProxy(hv, "global '" + ks + "'")));
                return new ValueTask<int>(ctx.Return(ToLuaPreserve(hv)));
            }));
            mt["__newindex"] = new LuaValue(new LuaFunction("g_newindex", (ctx, ct) =>
            {
                var key = FromLua(ctx.GetArgument(1));
                var val = FromLuaPreserve(ctx.GetArgument(2));
                Engine.Host(1, new object[] { Engine.GlobalTable, key, val });
                return new ValueTask<int>(ctx.Return());
            }));
            s.Environment.Metatable = mt;
            // The host runtime owns the module system: interpreter code must see
            // OUR package/require, not Lua-CSharp's own copies that
            // OpenStandardLibraries installed (assigning Nil does not fall through,
            // so overwrite them with proxies of the host values).
            foreach (var g in new[] { "package", "require", "dofile", "loadfile" })
            {
                var r = Engine.Host(0, new object[] { Engine.GlobalTable, g });
                object hv = r.Length > 0 ? r[0] : null;
                if (hv != null) s.Environment[g] = ToLua(hv);
            }
            // the interpreter's _ENV maps back to the host global table, so a chunk
            // that does `return _ENV` (default environment) yields _G.
            _proxyToHost.AddOrUpdate(s.Environment, Engine.GlobalTable);
            st = s;
            return s;
        }

        // load(code, name) -> closure | (nil, errmsg)
        static object[] LoadBody(string code, string name)
        {
            var s = St();
            LuaFunction clo;
            try { clo = s.Load(code.AsSpan(), name, s.Environment); }
            catch (Exception e) { return new object[] { null, e.Message }; }
            return WrapClosure(clo);
        }

        // load(code, name, env): load the chunk with a custom _ENV (the host table
        // env, exposed to the chunk as a Lua-CSharp table proxy).
        static object[] LoadBodyEnv(string code, string name, object env)
        {
            var s = St();
            LuaFunction clo;
            try
            {
                LuaTable envTable;
                if (ReferenceEquals(env, Engine.NilEnv))
                {
                    // present-but-nil env: _ENV must read back as nil. Use an empty
                    // table bound to host null so `return _ENV` yields nil.
                    envTable = new LuaTable();
                    _proxyToHost.AddOrUpdate(envTable, null);
                }
                else
                {
                    envTable = TableProxy(env).Read<LuaTable>();
                }
                clo = s.Load(code.AsSpan(), name, envTable);
            }
            catch (Exception e) { return new object[] { null, e.Message }; }
            return WrapClosure(clo);
        }

        // string.find/match/gmatch/gsub via Lua-CSharp pattern matching
        static object[] StrCallBody(string fn, object[] args)
        {
            var s = St();
            var t = new LuaTable();
            for (int i = 0; i < args.Length; i++) t[i + 1] = ToLua(args[i]);
            s.Environment["__A"] = new LuaValue(t);
            s.Environment["__N"] = new LuaValue(args.Length);
            LuaValue[] res = s.DoStringAsync(
                "return string." + fn + "(table.unpack(__A, 1, __N))"
            ).GetAwaiter().GetResult();
            var outp = new object[res.Length];
            for (int i = 0; i < res.Length; i++) outp[i] = FromLua(res[i]);
            return outp;
        }

        // Wraps a Lua-CSharp function/table value stored in the host global table,
        // so it round-trips with its native identity preserved.
        sealed class InterpBox { public LuaValue V; public InterpBox(LuaValue v) { V = v; } }

        // like FromLua, but boxes functions/tables instead of proxying them
        static object FromLuaPreserve(LuaValue v)
        {
            if (v.Type == LuaValueType.Function || v.Type == LuaValueType.Table)
                return new InterpBox(v);
            return FromLua(v);
        }

        // like ToLua, but unboxes a previously boxed native value
        static LuaValue ToLuaPreserve(object o)
        {
            if (o is InterpBox b) return b.V;
            return ToLua(o);
        }

        // Maps a Lua-CSharp proxy (created from a host table/function) back to its
        // original host object, so a value that crosses host->interp->host keeps its
        // identity (e.g. `return _ENV` yields the same table; `return d` the same fn).
        static readonly System.Runtime.CompilerServices.ConditionalWeakTable<object, object> _proxyToHost
            = new System.Runtime.CompilerServices.ConditionalWeakTable<object, object>();

        // ---- value conversion between Lua-CSharp and host values ----
        static object FromLua(LuaValue v)
        {
            switch (v.Type)
            {
                case LuaValueType.Nil: return null;
                case LuaValueType.Boolean: return v.Read<bool>();
                case LuaValueType.Number: return v.Read<double>();
                case LuaValueType.String: return v.Read<string>();
                case LuaValueType.Table:
                    {
                        var lt = v.Read<LuaTable>();
                        return _proxyToHost.TryGetValue(lt, out var ht) ? ht : ToHostTable(lt);
                    }
                case LuaValueType.Function:
                    {
                        var lf = v.Read<LuaFunction>();
                        return _proxyToHost.TryGetValue(lf, out var hf) ? hf : ToHostFunc(lf);
                    }
                default: return null;
            }
        }

        static bool HostBool(int op, object o)
        {
            var r = Engine.Host(op, new object[] { o });
            return r.Length > 0 && r[0] is bool b && b;
        }

        static LuaValue ToLua(object o)
        {
            if (o == null) return LuaValue.Nil;
            if (o is bool b) return new LuaValue(b);
            if (o is double d) return new LuaValue(d);
            if (o is int ii) return new LuaValue((double)ii);
            if (o is string s) return new LuaValue(s);
            if (HostBool(6, o)) return TableProxy(o);
            if (HostBool(3, o)) return FuncProxy(o);
            return LuaValue.Nil;
        }

        static LuaValue TableProxy(object ot)
        {
            var t = new LuaTable();
            var mt = new LuaTable();
            mt["__index"] = new LuaValue(new LuaFunction("t_idx", (ctx, ct) =>
            {
                var k = FromLua(ctx.GetArgument(1));
                // op 10 = metatable-aware index, so a host table's __index (e.g. a
                // table whose metatable points at the string library) is honored.
                var v = Engine.Host(10, new object[] { ot, k });
                return new ValueTask<int>(ctx.Return(ToLuaPreserve(v.Length > 0 ? v[0] : null)));
            }));
            mt["__newindex"] = new LuaValue(new LuaFunction("t_nidx", (ctx, ct) =>
            {
                var k = FromLua(ctx.GetArgument(1));
                var vv = FromLua(ctx.GetArgument(2));
                Engine.Host(1, new object[] { ot, k, vv });
                return new ValueTask<int>(ctx.Return());
            }));
            mt["__tostring"] = new LuaValue(new LuaFunction("t_tostr", (ctx, ct) =>
            {
                var sres = Engine.Host(7, new object[] { ot });
                string str = sres.Length > 0 ? sres[0] as string : null;
                return new ValueTask<int>(ctx.Return(new LuaValue(str ?? "")));
            }));
            t.Metatable = mt;
            _proxyToHost.AddOrUpdate(t, ot);
            return new LuaValue(t);
        }

        static LuaValue FuncProxy(object oc, string callName = null)
        {
            var fn = new LuaFunction("hostfn", (ctx, ct) =>
            {
                int n = ctx.ArgumentCount;
                var ca = new object[n + 1];
                ca[0] = oc;
                for (int i = 0; i < n; i++) ca[i + 1] = FromLua(ctx.GetArgument(i));
                object[] res;
                if (callName != null)
                {
                    // interp call sites participate in call-name tracking too
                    Engine.PushCallName(callName);
                    try { res = Engine.Host(4, ca); }
                    finally { Engine.PopCallName(); }
                }
                else res = Engine.Host(4, ca);
                var rv = new LuaValue[res.Length];
                for (int i = 0; i < res.Length; i++) rv[i] = ToLua(res[i]);
                return new ValueTask<int>(ctx.Return(rv));
            });
            _proxyToHost.AddOrUpdate(fn, oc);
            return new LuaValue(fn);
        }

        static object ToHostTable(LuaTable t)
        {
            var ht = Engine.Host(2, EMPTY)[0];
            // copy ALL pairs (array + hash) — a chunk returning e.g. its _ENV
            // carries string keys that a 1..n walk would silently drop.
            var key = LuaValue.Nil;
            while (t.TryGetNext(key, out var pair))
            {
                Engine.Host(1, new object[] { ht, FromLua(pair.Key), FromLua(pair.Value) });
                key = pair.Key;
            }
            return ht;
        }

        static object ToHostFunc(LuaFunction f)
        {
            Func<object[], object[]> body = (args) =>
            {
                var s = St();
                // push the call arguments, then invoke f with that arg count so
                // upvalue-capturing closures stored as globals see their params.
                var stack = s.Stack;
                for (int i = 0; i < args.Length; i++) stack.Push(ToLua(args[i]));
                int n = s.RunAsync(f, args.Length).GetAwaiter().GetResult();
                var sv = s.GetStackValues();
                var outp = new object[n];
                for (int i = 0; i < n; i++) outp[i] = FromLua(sv[sv.Length - n + i]);
                return outp;
            };
            return Engine.Host(5, new object[] { body })[0];
        }
    }
}
