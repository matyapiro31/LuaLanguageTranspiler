using System;
using System.Threading.Tasks;
using Lua;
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

        public static void Register()
        {
            Engine.LoadImpl = LoadBody;
            Engine.StrCallImpl = StrCallBody;
        }

        static LuaState St()
        {
            if (st != null) return st;
            var s = LuaState.Create();
            s.OpenStandardLibraries();
            // missing globals route to the host's global table (shared state)
            var mt = new LuaTable();
            mt["__index"] = new LuaValue(new LuaFunction("g_index", (ctx, ct) =>
            {
                var key = FromLua(ctx.GetArgument(1));
                var v = Engine.Host(0, new object[] { Engine.GlobalTable, key });
                return new ValueTask<int>(ctx.Return(ToLua(v.Length > 0 ? v[0] : null)));
            }));
            mt["__newindex"] = new LuaValue(new LuaFunction("g_newindex", (ctx, ct) =>
            {
                var key = FromLua(ctx.GetArgument(1));
                var val = FromLua(ctx.GetArgument(2));
                Engine.Host(1, new object[] { Engine.GlobalTable, key, val });
                return new ValueTask<int>(ctx.Return());
            }));
            s.Environment.Metatable = mt;
            st = s;
            return s;
        }

        // load(code, name) -> closure | (nil, errmsg)
        static object[] LoadBody(string code, string name)
        {
            var s = St();
            try { s.Load(code.AsSpan(), name, s.Environment); }
            catch (Exception e) { return new object[] { null, e.Message }; }
            string src = code;
            Func<object[], object[]> body = (args) =>
            {
                LuaValue[] res = s.DoStringAsync(src).GetAwaiter().GetResult();
                var outp = new object[res.Length];
                for (int i = 0; i < res.Length; i++) outp[i] = FromLua(res[i]);
                return outp;
            };
            var clo = Engine.Host(5, new object[] { body });
            return new object[] { clo.Length > 0 ? clo[0] : null };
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

        // ---- value conversion between Lua-CSharp and host values ----
        static object FromLua(LuaValue v)
        {
            switch (v.Type)
            {
                case LuaValueType.Nil: return null;
                case LuaValueType.Boolean: return v.Read<bool>();
                case LuaValueType.Number: return v.Read<double>();
                case LuaValueType.String: return v.Read<string>();
                case LuaValueType.Table: return ToHostTable(v.Read<LuaTable>());
                case LuaValueType.Function: return ToHostFunc(v.Read<LuaFunction>());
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
                var v = Engine.Host(0, new object[] { ot, k });
                return new ValueTask<int>(ctx.Return(ToLua(v.Length > 0 ? v[0] : null)));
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
            return new LuaValue(t);
        }

        static LuaValue FuncProxy(object oc)
        {
            return new LuaValue(new LuaFunction("hostfn", (ctx, ct) =>
            {
                int n = ctx.ArgumentCount;
                var ca = new object[n + 1];
                ca[0] = oc;
                for (int i = 0; i < n; i++) ca[i + 1] = FromLua(ctx.GetArgument(i));
                var res = Engine.Host(4, ca);
                var rv = new LuaValue[res.Length];
                for (int i = 0; i < res.Length; i++) rv[i] = ToLua(res[i]);
                return new ValueTask<int>(ctx.Return(rv));
            }));
        }

        static object ToHostTable(LuaTable t)
        {
            var ht = Engine.Host(2, EMPTY)[0];
            for (int i = 1; ; i++)
            {
                var v = t[i];
                if (v.Type == LuaValueType.Nil) break;
                Engine.Host(1, new object[] { ht, (double)i, FromLua(v) });
            }
            return ht;
        }

        static object ToHostFunc(LuaFunction f)
        {
            Func<object[], object[]> body = (args) =>
            {
                var s = St();
                int n = s.RunAsync(f).GetAwaiter().GetResult();
                var sv = s.GetStackValues();
                var outp = new object[n];
                for (int i = 0; i < n; i++) outp[i] = FromLua(sv[sv.Length - n + i]);
                return outp;
            };
            return Engine.Host(5, new object[] { body })[0];
        }
    }
}
