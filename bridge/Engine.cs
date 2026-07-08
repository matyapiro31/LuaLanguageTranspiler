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
        public static Func<string, string, object, object[]> LoadEnvImpl;
        public static Func<string, object[], object[]> StrCallImpl;
        // ---- call-name tracking (debug.getinfo(level, "n")) --------------------
        // Non-tail call sites push their callee description ("global 'F'"); tail
        // calls don't (matching Lua, where a tail call loses the name). Per-thread
        // so coroutines get independent stacks.
        [ThreadStatic] static System.Collections.Generic.List<string> _callNames;

        public static void PushCallName(string hint)
            => (_callNames ??= new System.Collections.Generic.List<string>()).Add(hint);
        public static void PopCallName()
        {
            var l = _callNames;
            if (l != null && l.Count > 0) l.RemoveAt(l.Count - 1);
        }
        static string HintAt(int level)
        {
            var l = _callNames;
            if (l == null) return null;
            int i = l.Count - 1 - level;   // top = level 0 (the getinfo call itself)
            return (i >= 0 && i < l.Count) ? l[i] : null;
        }
        // "global 'F'" -> "F"
        public static string CallName(int level)
        {
            var h = HintAt(level);
            if (h == null) return null;
            int a = h.IndexOf('\''), b = h.LastIndexOf('\'');
            return (a >= 0 && b > a) ? h.Substring(a + 1, b - a - 1) : null;
        }
        // "global 'F'" -> "global"
        public static string CallNameWhat(int level)
        {
            var h = HintAt(level);
            if (h == null) return null;
            int sp = h.IndexOf(' ');
            return sp > 0 ? h.Substring(0, sp) : h;
        }

        // debug-mode introspection of interpreter-loaded functions (debug build only)
        public static Func<object, int, object[]> GetUpvalueImpl;
        public static Func<object, int, object, object[]> SetUpvalueImpl;
        public static Func<object, string> FuncSourceImpl;

        public static object[] GetUpvalue(object f, int n)
            => GetUpvalueImpl != null ? GetUpvalueImpl(f, n) : Empty;
        public static object[] SetUpvalue(object f, int n, object v)
            => SetUpvalueImpl != null ? SetUpvalueImpl(f, n, v) : Empty;
        public static string FuncSource(object f)
            => FuncSourceImpl != null ? FuncSourceImpl(f) : null;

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

        // Lua source preprocessing: drop a leading UTF-8 BOM and, like the
        // reference loader, a first line starting with '#' (shebang line).
        static string StripChunkPrefix(string code)
        {
            if (string.IsNullOrEmpty(code)) return code;
            if (code[0] == '﻿') code = code.Substring(1);
            else if (code.Length >= 3 && code[0] == (char)0xEF && code[1] == (char)0xBB && code[2] == (char)0xBF)
                code = code.Substring(3);
            if (code.Length > 0 && code[0] == '#')
            {
                int nl = code.IndexOf('\n');
                code = nl < 0 ? "" : code.Substring(nl);   // keep the newline (line numbers)
            }
            return code;
        }

        // --- string.dump emulation -------------------------------------------
        // We have no Lua bytecode (this is a transpiler), so string.dump registers
        // the live closure and returns an opaque, binary-signed handle. load()
        // recognises the handle and hands back the same closure. This faithfully
        // reproduces an in-process dump->load round-trip (what the test suite does);
        // it does NOT produce portable bytecode (a different process can't reload).
        static readonly string DumpSig = "LuaR";   // ESC (0x1b) prefix => binary
        static readonly System.Collections.Generic.List<object> _dumpReg
            = new System.Collections.Generic.List<object>();

        public static string DumpFunc(object fn)
        {
            int id;
            lock (_dumpReg) { id = _dumpReg.Count; _dumpReg.Add(fn); }
            return DumpSig + id + "\n";
        }

        static object DumpLookup(string code)
        {
            if (!code.StartsWith(DumpSig)) return null;
            int nl = code.IndexOf('\n');
            if (nl < 0) return null;
            if (!int.TryParse(code.Substring(DumpSig.Length, nl - DumpSig.Length), out int id)) return null;
            lock (_dumpReg) return id >= 0 && id < _dumpReg.Count ? _dumpReg[id] : null;
        }

        // Sentinel passed as _ENV when load's env arg is present but nil, so the
        // chunk's _ENV is actually nil (distinct from "env argument absent").
        public static readonly object NilEnv = new object();

        // load(code[, chunkname]) -> closure | (nil, errmsg)
        public static object[] Load(string code, string chunkname) => LoadCore(code, chunkname, null, null, false);

        // load with an explicit _ENV table (4th arg of Lua's load)
        public static object[] Load(string code, string chunkname, object env) => LoadCore(code, chunkname, null, env, env != null);

        // Core loader: applies the text/binary mode rules, resolves a dump handle,
        // or loads a text chunk through the interpreter. envGiven distinguishes a
        // present-but-nil env (=> _ENV is nil) from an absent env (=> _ENV is _G).
        // Lua's short-source id for an unnamed string chunk: [string "first line…"].
        // Used as the default chunk name so error messages read like the reference.
        static string ChunkId(string code)
        {
            string s = code ?? "";
            bool truncated = false;
            int nl = s.IndexOf('\n');
            if (nl >= 0) { s = s.Substring(0, nl); truncated = true; }
            const int max = 45;
            if (s.Length > max) { s = s.Substring(0, max); truncated = true; }
            return "[string \"" + s + (truncated ? "..." : "") + "\"]";
        }

        public static object[] LoadCore(string code, string chunkname, string mode, object env, bool envGiven)
        {
            // the interpreter formats a nameless string chunk into [string "..."]
            // itself, so pass the raw source as its name (matches Lua's default).
            string name = chunkname ?? (code ?? "");
            string display = chunkname ?? ChunkId(code);   // for our own error text
            // skip a leading BOM / '#' shebang line first (like luaL_loadfilex),
            // then classify the remaining chunk as binary or text.
            code = StripChunkPrefix(code ?? "");
            // the shebang strip keeps the newline (for line numbers); if a binary
            // chunk follows the comment, drop that newline so it's detected.
            if (code.Length >= 2 && code[0] == '\n' && code[1] == (char)0x1b) code = code.Substring(1);
            bool isBinary = code.Length > 0 && code[0] == (char)0x1b;
            string m = mode ?? "bt";
            if (isBinary && m.IndexOf('b') < 0)
                return new object[] { null, display + ": attempt to load a binary chunk (mode is '" + m + "')" };
            if (!isBinary && m.IndexOf('t') < 0)
                return new object[] { null, display + ": attempt to load a text chunk (mode is '" + m + "')" };
            if (isBinary)
            {
                var fn = DumpLookup(code);
                // dump/load produces a fresh function: same code, nil upvalues
                if (fn != null) return new object[] { Host(11, new object[] { fn })[0] };
                return new object[] { null, display + ": cannot load this binary chunk" };
            }
            object useEnv = env;
            if (envGiven && env == null) useEnv = NilEnv;   // explicit nil _ENV
            if (useEnv != null && LoadEnvImpl != null) return LoadEnvImpl(code, name, useEnv);
            if (LoadImpl != null) return LoadImpl(code, name);
            return new object[] { null, "load is unavailable: this build excludes the Lua interpreter" };
        }

        // load(chunk[, name[, mode[, env]]]) where chunk is a string or a reader
        // function returning string pieces until nil/"". Used by B_load.
        public static object[] LoadDispatch(object chunk, string chunkname, string mode, object env, bool envGiven)
        {
            string code;
            if (chunk is string s) code = s;
            else
            {
                var sb = new System.Text.StringBuilder();
                try
                {
                    while (true)
                    {
                        var r = Host(4, new object[] { chunk });
                        object piece = r.Length > 0 ? r[0] : null;
                        if (piece == null) break;                 // nil ends the chunk
                        string p = piece as string;
                        if (p == null && piece is double d) p = HostNum(d);
                        if (p == null)                            // non-string, non-nil -> error
                            return new object[] { null, "reader function must return a string" };
                        if (p.Length == 0) break;                 // "" ends the chunk
                        sb.Append(p);
                    }
                }
                catch (Exception e)
                {
                    // an error inside the reader is reported like a load failure
                    return new object[] { null, e.Message };
                }
                code = sb.ToString();
            }
            return LoadCore(code, chunkname, mode, env, envGiven);
        }

        static string HostNum(double d)
        {
            var r = Host(7, new object[] { d });
            return r.Length > 0 ? r[0] as string : null;
        }

        // string.find/match/gmatch/gsub — pure-C# Lua pattern matcher (LuaPattern.cs),
        // so patterns work in interpreter-less release builds too.
        public static object[] StrCall(string fn, object[] args)
        {
            switch (fn)
            {
                case "find": return P_Find(args);
                case "match": return P_Match(args);
                case "gmatch": return P_GMatch(args);
                case "gsub": return P_GSub(args);
            }
            if (StrCallImpl != null) return StrCallImpl(fn, args);
            throw new InvalidOperationException("string." + fn + " is not supported");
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
