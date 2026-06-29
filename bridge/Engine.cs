using System;
using System.Reflection;

namespace LuaBridge
{
    // Single dispatch callback into the host (our IL runtime). Avoids the bridge
    // needing to reference the host's value types.
    //   op 0 rawget     a=[table,key]        -> [value]
    //   op 1 rawset     a=[table,key,val]    -> []
    //   op 2 newtable   a=[]                 -> [table]
    //   op 3 iscallable a=[v]                -> [bool]
    //   op 4 call       a=[fn,arg0,arg1,...] -> [results...]
    //   op 5 makeclo    a=[Func<object[],object[]>] -> [closure]
    //   op 6 istable    a=[v]                -> [bool]
    //   op 7 tostr      a=[v]                -> [string]
    //   op 8 errval     a=[exception]        -> [lua value]
    //   op 9 raise      a=[value]            -> throws
    public delegate object[] HostFn(int op, object[] a);

    // The core bridge: pure C#, no dependency on the Lua interpreter. Everything
    // here works in interpreter-less AOT builds. `load` and string-pattern ops are
    // pluggable: a debug build drops in `luabridge.interp.dll` (which references
    // Lua-CSharp) to provide them; a release build simply omits it.
    public static partial class Engine
    {
        static object G;
        static HostFn H;
        internal static readonly object[] Empty = Array.Empty<object>();

        // pluggable interpreter hooks (set by luabridge.interp at startup)
        public static Func<string, string, object[]> LoadImpl;
        public static Func<string, object[], object[]> StrCallImpl;

        public static void Init(object g, HostFn h)
        {
            G = g;
            H = h;
            TryLoadInterpreter();
        }

        // host accessors for the optional interpreter assembly
        public static object[] Host(int op, object[] a) => H(op, a);
        public static object GlobalTable => G;

        // If luabridge.interp.dll is deployed (debug build), load it and let it
        // register the interpreter hooks. In a release build it is absent and this
        // is a no-op, leaving load()/patterns to report a clear error.
        static void TryLoadInterpreter()
        {
            try
            {
                var asm = Assembly.Load("luabridge.interp");
                var t = asm.GetType("LuaBridge.Interp");
                t?.GetMethod("Register", BindingFlags.Public | BindingFlags.Static)?.Invoke(null, null);
            }
            catch
            {
                // no interpreter in this build
            }
        }

        // load(code[, chunkname]) -> closure | (nil, errmsg)
        public static object[] Load(string code, string chunkname)
        {
            if (LoadImpl != null) return LoadImpl(code, chunkname ?? "=(load)");
            return new object[] { null, "load is unavailable: this build excludes the Lua interpreter" };
        }

        // string.find/match/gmatch/gsub — delegated to the interpreter (Lua patterns)
        public static object[] StrCall(string fn, object[] args)
        {
            if (StrCallImpl != null) return StrCallImpl(fn, args);
            throw new InvalidOperationException(
                "string." + fn + " (Lua pattern matching) requires the interpreter, excluded from this build");
        }

        // ---- pure number parsing (no interpreter) ----

        // Lua string -> number coercion: decimal, hex int, and hex float.
        public static object Str2Num(string s)
        {
            if (s == null) return null;
            s = s.Trim();
            if (s.Length == 0) return null;
            string body = s;
            bool neg = false;
            if (body.StartsWith("+")) body = body.Substring(1);
            else if (body.StartsWith("-")) { neg = true; body = body.Substring(1); }
            if (body.Length >= 2 && body[0] == '0' && (body[1] == 'x' || body[1] == 'X'))
            {
                double? h = ParseHex(body.Substring(2));
                if (h == null) return null;
                return (object)(neg ? -h.Value : h.Value);
            }
            // a Lua decimal numeral must start with a digit or '.'; rejects inf/nan
            if (body.Length == 0 || !(char.IsDigit(body[0]) || body[0] == '.')) return null;
            if (double.TryParse(s, System.Globalization.NumberStyles.Float,
                                System.Globalization.CultureInfo.InvariantCulture, out var d))
                return d;
            return null;
        }

        public static object Str2NumBase(string s, double baseD)
        {
            if (s == null) return null;
            int b = (int)baseD;
            s = s.Trim();
            if (s.Length == 0 || b < 2 || b > 36) return null;
            bool neg = false;
            if (s.StartsWith("-")) { neg = true; s = s.Substring(1); }
            else if (s.StartsWith("+")) s = s.Substring(1);
            if (s.Length == 0) return null;
            long val = 0;
            foreach (char c in s)
            {
                int dv;
                if (c >= '0' && c <= '9') dv = c - '0';
                else if (c >= 'a' && c <= 'z') dv = c - 'a' + 10;
                else if (c >= 'A' && c <= 'Z') dv = c - 'A' + 10;
                else return null;
                if (dv >= b) return null;
                val = val * b + dv;
            }
            return (object)(double)(neg ? -val : val);
        }

        static int HexVal(char c)
        {
            if (c >= '0' && c <= '9') return c - '0';
            if (c >= 'a' && c <= 'f') return c - 'a' + 10;
            if (c >= 'A' && c <= 'F') return c - 'A' + 10;
            return -1;
        }

        static double? ParseHex(string h)
        {
            int p = h.IndexOfAny(new[] { 'p', 'P' });
            int exp = 0;
            string mant = h;
            if (p >= 0)
            {
                mant = h.Substring(0, p);
                if (!int.TryParse(h.Substring(p + 1), System.Globalization.NumberStyles.AllowLeadingSign,
                                  System.Globalization.CultureInfo.InvariantCulture, out exp)) return null;
            }
            int dot = mant.IndexOf('.');
            string ip = dot >= 0 ? mant.Substring(0, dot) : mant;
            string fp = dot >= 0 ? mant.Substring(dot + 1) : "";
            if (ip.Length == 0 && fp.Length == 0) return null;
            double val = 0;
            foreach (char c in ip) { int dv = HexVal(c); if (dv < 0) return null; val = val * 16 + dv; }
            double scale = 1.0 / 16;
            foreach (char c in fp) { int dv = HexVal(c); if (dv < 0) return null; val += dv * scale; scale /= 16; }
            return val * Math.Pow(2, exp);
        }
    }
}
