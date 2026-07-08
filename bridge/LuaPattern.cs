using System;
using System.Text;

namespace LuaBridge
{
    // Pure-C# port of Lua's pattern matcher (lstrlib.c): find/match/gmatch/gsub.
    // No interpreter dependency, so string patterns work in release/AOT builds.
    public static partial class Engine
    {
        const int CAP_UNFINISHED = -1;
        const int CAP_POSITION = -2;
        const int MAXCCALLS = 200;
        const int MAXCAPTURES = 32;

        sealed class MS
        {
            public string s, p;
            public int level;
            public int depth = MAXCCALLS;
            public readonly int[] capStart = new int[MAXCAPTURES];
            public readonly int[] capLen = new int[MAXCAPTURES];
            public MS(string s, string p) { this.s = s; this.p = p; }
        }

        static Exception PatErr(string m) => new InvalidOperationException(m);

        // ---- ctype (ASCII) ----
        static bool IsAlpha(int c) => (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
        static bool IsDigit(int c) => c >= '0' && c <= '9';
        static bool IsXdigit(int c) => IsDigit(c) || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F');
        static bool IsSpace(int c) => c == ' ' || (c >= 9 && c <= 13);
        static bool IsCntrl(int c) => c < 32 || c == 127;
        static bool IsPunct(int c) => c > 32 && c < 127 && !IsAlpha(c) && !IsDigit(c);
        static bool IsUpperAscii(int c) => c >= 'A' && c <= 'Z';

        static bool MatchClass(int c, char cl)
        {
            bool res;
            switch (char.ToLowerInvariant(cl))
            {
                case 'a': res = IsAlpha(c); break;
                case 'c': res = IsCntrl(c); break;
                case 'd': res = IsDigit(c); break;
                case 'g': res = c > 32 && c < 127; break;
                case 'l': res = c >= 'a' && c <= 'z'; break;
                case 'p': res = IsPunct(c); break;
                case 's': res = IsSpace(c); break;
                case 'u': res = c >= 'A' && c <= 'Z'; break;
                case 'w': res = IsAlpha(c) || IsDigit(c); break;
                case 'x': res = IsXdigit(c); break;
                case 'z': res = c == 0; break;   // Lua 5.1 %z (NUL); harmless to keep
                default: return cl == c;
            }
            if (IsUpperAscii(cl)) res = !res;
            return res;
        }

        // index of the char after the class that starts at p
        static int ClassEnd(MS ms, int p)
        {
            char c = ms.p[p++];
            if (c == '%')
            {
                if (p >= ms.p.Length) throw PatErr("malformed pattern (ends with '%')");
                return p + 1;
            }
            if (c == '[')
            {
                if (p < ms.p.Length && ms.p[p] == '^') p++;
                do
                {
                    if (p >= ms.p.Length) throw PatErr("malformed pattern (missing ']')");
                    c = ms.p[p++];
                    if (c == '%')
                    {
                        if (p >= ms.p.Length) throw PatErr("malformed pattern (ends with '%')");
                        p++;
                    }
                } while (p >= ms.p.Length || ms.p[p] != ']');
                return p + 1;
            }
            return p;
        }

        static bool MatchBracket(MS ms, int c, int p, int ec)
        {
            bool sig = true;
            if (ms.p[p + 1] == '^') { sig = false; p++; }
            while (++p < ec)
            {
                if (ms.p[p] == '%')
                {
                    p++;
                    if (MatchClass(c, ms.p[p])) return sig;
                }
                else if (p + 2 < ec && ms.p[p + 1] == '-')
                {
                    if (ms.p[p] <= c && c <= ms.p[p + 2]) return sig;
                    p += 2;
                }
                else if (ms.p[p] == c) return sig;
            }
            return !sig;
        }

        static bool SingleMatch(MS ms, int sIdx, int p, int ep)
        {
            if (sIdx >= ms.s.Length) return false;
            int c = ms.s[sIdx];
            switch (ms.p[p])
            {
                case '.': return true;
                case '%': return MatchClass(c, ms.p[p + 1]);
                case '[': return MatchBracket(ms, c, p, ep - 1);
                default: return ms.p[p] == c;
            }
        }

        static int MatchBalance(MS ms, int sIdx, int p)
        {
            if (p + 1 >= ms.p.Length) throw PatErr("malformed pattern (missing arguments to '%b')");
            if (sIdx >= ms.s.Length || ms.s[sIdx] != ms.p[p]) return -1;
            char b = ms.p[p], e = ms.p[p + 1];
            int cont = 1;
            int i = sIdx + 1;
            while (i < ms.s.Length)
            {
                if (ms.s[i] == e) { if (--cont == 0) return i + 1; }
                else if (ms.s[i] == b) cont++;
                i++;
            }
            return -1;
        }

        static int MaxExpand(MS ms, int sIdx, int p, int ep)
        {
            int i = 0;
            while (SingleMatch(ms, sIdx + i, p, ep)) i++;
            while (i >= 0)
            {
                int r = DoMatch(ms, sIdx + i, ep + 1);
                if (r >= 0) return r;
                i--;
            }
            return -1;
        }

        static int MinExpand(MS ms, int sIdx, int p, int ep)
        {
            for (;;)
            {
                int r = DoMatch(ms, sIdx, ep + 1);
                if (r >= 0) return r;
                else if (SingleMatch(ms, sIdx, p, ep)) sIdx++;
                else return -1;
            }
        }

        static int StartCapture(MS ms, int sIdx, int p, int what)
        {
            int level = ms.level;
            if (level >= MAXCAPTURES) throw PatErr("too many captures");
            ms.capStart[level] = sIdx;
            ms.capLen[level] = what;
            ms.level = level + 1;
            int r = DoMatch(ms, sIdx, p);
            if (r < 0) ms.level--;
            return r;
        }

        static int EndCapture(MS ms, int sIdx, int p)
        {
            int l = -1;
            for (int i = ms.level - 1; i >= 0; i--)
                if (ms.capLen[i] == CAP_UNFINISHED) { l = i; break; }
            if (l < 0) throw PatErr("invalid pattern capture");
            ms.capLen[l] = sIdx - ms.capStart[l];
            int r = DoMatch(ms, sIdx, p);
            if (r < 0) ms.capLen[l] = CAP_UNFINISHED;
            return r;
        }

        static int MatchCapture(MS ms, int sIdx, int l)
        {
            l -= '1';
            if (l < 0 || l >= ms.level || ms.capLen[l] == CAP_UNFINISHED)
                throw PatErr("invalid capture index");
            int len = ms.capLen[l];
            if (ms.s.Length - sIdx >= len &&
                string.CompareOrdinal(ms.s, ms.capStart[l], ms.s, sIdx, len) == 0)
                return sIdx + len;
            return -1;
        }

        // returns end index in s, or -1 on failure
        static int DoMatch(MS ms, int sIdx, int p)
        {
            if (ms.depth-- == 0) throw PatErr("pattern too complex");
            try
            {
                while (p < ms.p.Length)
                {
                    switch (ms.p[p])
                    {
                        case '(':
                            return (p + 1 < ms.p.Length && ms.p[p + 1] == ')')
                                ? StartCapture(ms, sIdx, p + 2, CAP_POSITION)
                                : StartCapture(ms, sIdx, p + 1, CAP_UNFINISHED);
                        case ')':
                            return EndCapture(ms, sIdx, p + 1);
                        case '$':
                            if (p + 1 == ms.p.Length)
                                return sIdx == ms.s.Length ? sIdx : -1;
                            break;
                        case '%':
                            {
                                if (p + 1 >= ms.p.Length) throw PatErr("malformed pattern (ends with '%')");
                                char nx = ms.p[p + 1];
                                if (nx == 'b')
                                {
                                    sIdx = MatchBalance(ms, sIdx, p + 2);
                                    if (sIdx < 0) return -1;
                                    p += 4; continue;
                                }
                                if (nx == 'f')
                                {
                                    p += 2;
                                    if (p >= ms.p.Length || ms.p[p] != '[')
                                        throw PatErr("missing '[' after '%f' in pattern");
                                    int ep0 = ClassEnd(ms, p);
                                    int prev = sIdx == 0 ? 0 : ms.s[sIdx - 1];
                                    int cur = sIdx < ms.s.Length ? ms.s[sIdx] : 0;
                                    if (!MatchBracket(ms, prev, p, ep0 - 1) &&
                                        MatchBracket(ms, cur, p, ep0 - 1))
                                    { p = ep0; continue; }
                                    return -1;
                                }
                                if (nx >= '0' && nx <= '9')
                                {
                                    sIdx = MatchCapture(ms, sIdx, nx);
                                    if (sIdx < 0) return -1;
                                    p += 2; continue;
                                }
                                break;
                            }
                    }
                    // default: a single pattern item, possibly quantified
                    int ep = ClassEnd(ms, p);
                    bool m = SingleMatch(ms, sIdx, p, ep);
                    char q = ep < ms.p.Length ? ms.p[ep] : '\0';
                    if (q == '?')
                    {
                        if (m) { int r = DoMatch(ms, sIdx + 1, ep + 1); if (r >= 0) return r; }
                        p = ep + 1; continue;
                    }
                    if (q == '+') return m ? MaxExpand(ms, sIdx + 1, p, ep) : -1;
                    if (q == '*') return MaxExpand(ms, sIdx, p, ep);
                    if (q == '-') return MinExpand(ms, sIdx, p, ep);
                    if (!m) return -1;
                    sIdx++; p = ep;
                }
                return sIdx;
            }
            finally { ms.depth++; }
        }

        // ---- capture extraction to host values ----
        static object OneCapture(MS ms, int i, int sIdx, int e)
        {
            if (i >= ms.level)
            {
                if (i == 0) return ms.s.Substring(sIdx, e - sIdx);   // whole match
                throw PatErr("invalid capture index");
            }
            if (ms.capLen[i] == CAP_POSITION) return (double)(ms.capStart[i] + 1);
            return ms.s.Substring(ms.capStart[i], ms.capLen[i]);
        }

        static object[] PushCaptures(MS ms, int sIdx, int e, bool wholeIfNone)
        {
            int n = (ms.level == 0 && wholeIfNone) ? 1 : ms.level;
            var outp = new object[n];
            for (int i = 0; i < n; i++) outp[i] = OneCapture(ms, i, sIdx, e);
            return outp;
        }

        static bool NoSpecials(string p)
        {
            foreach (char c in p)
                if ("^$*+?.([%-".IndexOf(c) >= 0) return false;
            return true;
        }

        static int PosRelat(int pos, int len)
        {
            if (pos >= 0) return pos;
            if (-pos > len) return 0;
            return len + pos + 1;
        }

        static string PStr(object[] a, int i) => i < a.Length ? HostStr(a[i]) : "";
        static int POptInt(object[] a, int i, int def)
            => (i < a.Length && a[i] != null) ? (int)NumArg(a[i]) : def;

        // ---- public ops dispatched from Engine.StrCall ----

        static object[] P_Find(object[] a)
        {
            string s = PStr(a, 0), p = PStr(a, 1);
            int init = PosRelat(POptInt(a, 2, 1), s.Length);
            if (init < 1) init = 1;
            if (init > s.Length + 1) return new object[] { null };
            // plain is truthy-tested (any value except nil/false)
            bool plain = a.Length > 3 && a[3] != null && !(a[3] is bool pb && !pb);
            if (plain || NoSpecials(p))
            {
                int idx = s.IndexOf(p, init - 1, StringComparison.Ordinal);
                if (idx < 0) return new object[] { null };
                return new object[] { (double)(idx + 1), (double)(idx + p.Length) };
            }
            var ms = new MS(s, p);
            bool anchor = p.Length > 0 && p[0] == '^';
            int pp = anchor ? 1 : 0;
            int si = init - 1;
            do
            {
                ms.level = 0; ms.depth = MAXCCALLS;
                int e = DoMatch(ms, si, pp);
                if (e >= 0)
                {
                    var caps = PushCaptures(ms, si, e, false);
                    var outp = new object[2 + caps.Length];
                    outp[0] = (double)(si + 1);
                    outp[1] = (double)e;
                    Array.Copy(caps, 0, outp, 2, caps.Length);
                    return outp;
                }
                si++;
            } while (si <= s.Length && !anchor);
            return new object[] { null };
        }

        static object[] P_Match(object[] a)
        {
            string s = PStr(a, 0), p = PStr(a, 1);
            int init = PosRelat(POptInt(a, 2, 1), s.Length);
            if (init < 1) init = 1;
            if (init > s.Length + 1) return new object[] { null };
            var ms = new MS(s, p);
            bool anchor = p.Length > 0 && p[0] == '^';
            int pp = anchor ? 1 : 0;
            int si = init - 1;
            do
            {
                ms.level = 0; ms.depth = MAXCCALLS;
                int e = DoMatch(ms, si, pp);
                if (e >= 0) return PushCaptures(ms, si, e, true);
                si++;
            } while (si <= s.Length && !anchor);
            return new object[] { null };
        }

        static object[] P_GMatch(object[] a)
        {
            string s = PStr(a, 0), p = PStr(a, 1);
            bool anchor = p.Length > 0 && p[0] == '^';
            int pp = anchor ? 1 : 0;
            int pos = 0;        // current search position
            int lastEnd = -1;   // end of previous match (to avoid empty-loop)
            Func<object[], object[]> iter = (args) =>
            {
                var ms = new MS(s, p);
                while (pos <= s.Length)
                {
                    ms.level = 0; ms.depth = MAXCCALLS;
                    int e = DoMatch(ms, pos, pp);
                    if (e >= 0 && e != lastEnd)
                    {
                        int start = pos;
                        lastEnd = e;
                        pos = (e > pos) ? e : pos + 1;
                        return PushCaptures(ms, start, e, true);
                    }
                    pos++;
                    if (anchor) break;
                }
                return Empty;   // iterator exhausted -> nil
            };
            return new object[] { Host(5, new object[] { iter })[0] };
        }

        static object[] P_GSub(object[] a)
        {
            string s = PStr(a, 0), p = PStr(a, 1);
            object repl = a.Length > 2 ? a[2] : null;
            int maxN = (a.Length > 3 && a[3] != null) ? (int)NumArg(a[3]) : int.MaxValue;

            int kind; // 0=string,1=table,2=function
            string replStr = null;
            if (repl is string rs) { kind = 0; replStr = rs; }
            else if (repl is double rd) { kind = 0; replStr = HostStr(rd); }
            else if (repl != null && Host(6, new object[] { repl })[0] is bool tb && tb) kind = 1;
            else if (repl != null && Host(3, new object[] { repl })[0] is bool cb && cb) kind = 2;
            else throw PatErr("bad argument #3 to 'gsub' (string/function/table expected)");

            var ms = new MS(s, p);
            bool anchor = p.Length > 0 && p[0] == '^';
            int pp = anchor ? 1 : 0;
            var sb = new StringBuilder();
            int si = 0, count = 0;
            while (count < maxN)
            {
                ms.level = 0; ms.depth = MAXCCALLS;
                int e = DoMatch(ms, si, pp);
                if (e >= 0)
                {
                    count++;
                    AppendReplacement(sb, ms, si, e, kind, replStr, repl);
                }
                if (e >= 0 && e > si) si = e;                 // advance past match
                else if (si < s.Length) sb.Append(s[si++]);   // empty match: keep one char
                else break;
                if (anchor) break;
            }
            sb.Append(s, si, s.Length - si);
            return new object[] { sb.ToString(), (double)count };
        }

        static void AppendReplacement(StringBuilder sb, MS ms, int si, int e,
                                      int kind, string replStr, object repl)
        {
            string whole = ms.s.Substring(si, e - si);
            object rv;
            if (kind == 0)
            {
                // string replacement with %0..%9 / %%
                for (int i = 0; i < replStr.Length; i++)
                {
                    char c = replStr[i];
                    if (c != '%') { sb.Append(c); continue; }
                    i++;
                    char n = i < replStr.Length ? replStr[i] : '\0';
                    if (n == '%') sb.Append('%');
                    else if (n == '0') sb.Append(whole);
                    else if (n >= '1' && n <= '9')
                    {
                        object cap = OneCapture(ms, n - '1', si, e);
                        sb.Append(cap is string cs ? cs : HostStr(cap));
                    }
                    else throw PatErr("invalid use of '%' in replacement string");
                }
                return;
            }
            if (kind == 1) // table: repl[capture1 or whole] (metatable-aware, like Lua)
            {
                object key = ms.level > 0 ? OneCapture(ms, 0, si, e) : whole;
                rv = Host(10, new object[] { repl, key })[0];
            }
            else // function: repl(captures...)
            {
                var caps = PushCaptures(ms, si, e, true);
                var callArgs = new object[caps.Length + 1];
                callArgs[0] = repl;
                Array.Copy(caps, 0, callArgs, 1, caps.Length);
                var r = Host(4, callArgs);
                rv = r.Length > 0 ? r[0] : null;
            }
            // nil/false -> keep original match
            if (rv == null || (rv is bool b && !b)) sb.Append(whole);
            else if (rv is string s2) sb.Append(s2);
            else if (rv is double d) sb.Append(HostStr(d));
            else throw PatErr("invalid replacement value (a " + TypeNameOf(rv) + ")");
        }

        static string TypeNameOf(object o)
        {
            if (o == null) return "nil";
            if (o is bool) return "boolean";
            if (o is double) return "number";
            if (o is string) return "string";
            return "value";
        }
    }
}
