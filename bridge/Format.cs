using System;
using System.Globalization;
using System.Text;

namespace LuaBridge
{
    // Pure-C# implementation of Lua's string.format (C printf subset). This keeps
    // the common formatting path free of the embedded interpreter so compiled Lua
    // can run in interpreter-less AOT environments. Only Lua-specific conversions
    // (%q, %a/%A) fall back to Lua-CSharp.
    public static partial class Engine
    {
        static readonly CultureInfo INV = CultureInfo.InvariantCulture;

        public static object[] Format(object[] args)
        {
            string fmt = args.Length > 0 ? HostStr(args[0]) : "";
            if (NeedsInterp(fmt))
                return StrCall("format", args);   // %q / %a -> exact Lua semantics

            var sb = new StringBuilder();
            int n = fmt.Length;
            int ai = 1;   // next argument index (args[0] is the format string)
            for (int i = 0; i < n; i++)
            {
                char c = fmt[i];
                if (c != '%') { sb.Append(c); continue; }
                i++;
                if (i >= n) break;
                if (fmt[i] == '%') { sb.Append('%'); continue; }

                // flags (Lua limits the flag run; an over-long run is "repeated flags")
                bool left = false, plus = false, space = false, zero = false, alt = false;
                int flagCount = 0;
                for (; i < n; i++)
                {
                    char f = fmt[i];
                    if (f == '-') left = true;
                    else if (f == '+') plus = true;
                    else if (f == ' ') space = true;
                    else if (f == '0') zero = true;
                    else if (f == '#') alt = true;
                    else break;
                    flagCount++;
                }
                if (flagCount > 5) throw Err("invalid conversion (repeated flags)");
                // width: at most 2 digits in Lua
                int width = 0, wd = 0;
                while (i < n && fmt[i] >= '0' && fmt[i] <= '9' && wd < 2) { width = width * 10 + (fmt[i] - '0'); i++; wd++; }
                if (i < n && fmt[i] >= '0' && fmt[i] <= '9') throw Err("invalid conversion (width or precision too long)");
                // precision: at most 2 digits
                int prec = -1;
                if (i < n && fmt[i] == '.')
                {
                    i++; prec = 0; int pd = 0;
                    while (i < n && fmt[i] >= '0' && fmt[i] <= '9' && pd < 2) { prec = prec * 10 + (fmt[i] - '0'); i++; pd++; }
                    if (i < n && fmt[i] >= '0' && fmt[i] <= '9') throw Err("invalid conversion (width or precision too long)");
                }
                if (i >= n) break;
                char conv = fmt[i];
                if ("diouxXeEfgGaAcsq".IndexOf(conv) < 0)
                    throw Err("invalid option '%" + conv + "' to 'format'");
                if (ai >= args.Length)
                    throw Err("bad argument #" + ai + " to 'format' (no value)");
                object arg = args[ai];
                ai++;

                string body;
                switch (conv)
                {
                    case 's':
                        body = HostStr(arg);
                        if (prec >= 0 && body.Length > prec) body = body.Substring(0, prec);
                        sb.Append(Pad(body, width, left, false));
                        continue;
                    case 'q':
                        sb.Append(Quote(arg));
                        continue;
                    case 'c':
                        sb.Append(Pad(((char)(int)NumArg(arg)).ToString(), width, left, false));
                        continue;
                    case 'd':
                    case 'i':
                        sb.Append(FmtInt(IntArgS(NumArg(arg)), width, prec, left, zero, plus, space));
                        continue;
                    case 'u':
                        sb.Append(FmtBase(IntArgU(NumArg(arg)), 10, false, width, prec, left, zero, false, ""));
                        continue;
                    case 'x':
                        sb.Append(FmtBase(IntArgU(NumArg(arg)), 16, false, width, prec, left, zero, alt, "0x"));
                        continue;
                    case 'X':
                        sb.Append(FmtBase(IntArgU(NumArg(arg)), 16, true, width, prec, left, zero, alt, "0X"));
                        continue;
                    case 'o':
                        sb.Append(FmtBase(IntArgU(NumArg(arg)), 8, false, width, prec, left, zero, alt, "0"));
                        continue;
                    case 'f':
                    case 'F':
                        sb.Append(PadNum(FmtF(NumArg(arg), prec < 0 ? 6 : prec, conv == 'F'), width, left, zero, plus, space));
                        continue;
                    case 'e':
                    case 'E':
                        sb.Append(PadNum(FmtE(NumArg(arg), prec < 0 ? 6 : prec, conv == 'E'), width, left, zero, plus, space));
                        continue;
                    case 'g':
                    case 'G':
                        sb.Append(PadNum(FmtG(NumArg(arg), prec < 0 ? 6 : (prec == 0 ? 1 : prec), conv == 'G', alt), width, left, zero, plus, space));
                        continue;
                    case 'a':
                    case 'A':
                        sb.Append(PadNum(FmtHexFloat(NumArg(arg), prec, conv == 'A'), width, left, zero, plus, space));
                        continue;
                    default:
                        // unknown: emit verbatim
                        sb.Append('%'); sb.Append(conv);
                        ai--;   // did not consume an argument
                        continue;
                }
            }
            return new object[] { sb.ToString() };
        }

        static Exception Err(string m) => new InvalidOperationException(m);

        static bool NeedsInterp(string fmt) => false;   // %q and %a/%A are pure C# now

        // string.format %a/%A — hexadecimal floating point, interpreter-free.
        static string FmtHexFloat(double d, int prec, bool upper)
        {
            if (double.IsNaN(d)) return upper ? "NAN" : "nan";
            if (double.IsInfinity(d)) return (d < 0 ? "-" : "") + (upper ? "INF" : "inf");
            long bits = BitConverter.DoubleToInt64Bits(d);
            bool neg = bits < 0;
            int rawExp = (int)((bits >> 52) & 0x7FF);
            long mant = bits & 0xFFFFFFFFFFFFFL;
            string lead; int exp;
            if (rawExp == 0)
            {
                if (mant == 0) { lead = "0"; exp = 0; }
                else { lead = "0"; exp = -1022; }          // subnormal
            }
            else { lead = "1"; exp = rawExp - 1023; }      // normal

            string hexd = upper ? "0123456789ABCDEF" : "0123456789abcdef";
            var frac = new StringBuilder(13);
            for (int k = 0; k < 13; k++) frac.Append(hexd[(int)((mant >> (48 - k * 4)) & 0xF)]);
            string fs = frac.ToString();
            if (prec < 0) fs = fs.TrimEnd('0');            // shortest exact form
            else if (prec < fs.Length) fs = fs.Substring(0, prec);
            else fs = fs.PadRight(prec, '0');

            string core = (upper ? "0X" : "0x") + lead + (fs.Length > 0 ? "." + fs : "")
                        + (upper ? "P" : "p") + (exp >= 0 ? "+" : "-") + Math.Abs(exp);
            return (neg ? "-" : "") + core;
        }

        // string.format %q — produce a value loadable back by Lua (pure C#)
        static string Quote(object o)
        {
            if (o == null) return "nil";
            if (o is bool b) return b ? "true" : "false";
            if (o is double d)
            {
                if (double.IsNaN(d)) return "(0/0)";
                if (double.IsInfinity(d)) return d < 0 ? "-1e9999" : "1e9999";
                if (d == Math.Floor(d)) return ((long)d).ToString(System.Globalization.CultureInfo.InvariantCulture);
                return d.ToString("R", System.Globalization.CultureInfo.InvariantCulture);
            }
            string s = o as string ?? HostStr(o);
            var sb = new StringBuilder(s.Length + 2);
            sb.Append('"');
            for (int k = 0; k < s.Length; k++)
            {
                char c = s[k];
                if (c == '"' || c == '\\' || c == '\n') { sb.Append('\\'); sb.Append(c); }
                else if (c < 32 || c == 127)
                {
                    // \ddd, padded to 3 digits if a digit follows (avoids ambiguity)
                    bool nextDigit = k + 1 < s.Length && s[k + 1] >= '0' && s[k + 1] <= '9';
                    sb.Append('\\').Append(((int)c).ToString(nextDigit ? "D3" : "D",
                        System.Globalization.CultureInfo.InvariantCulture));
                }
                else sb.Append(c);
            }
            sb.Append('"');
            return sb.ToString();
        }

        static string HostStr(object o)
        {
            if (o is string s) return s;
            var r = H(7, new object[] { o });   // host ToStr (honors __tostring)
            return r.Length > 0 ? r[0] as string ?? "" : "";
        }

        static double NumArg(object o)
        {
            if (o is double d) return d;
            if (o is string s) { var v = Str2Num(s); if (v is double dv) return dv; }
            if (o is bool || o == null) throw new InvalidOperationException("bad argument to 'format' (number expected)");
            throw new InvalidOperationException("bad argument to 'format' (number expected)");
        }

        // ---- field padding ----
        static string Pad(string s, int width, bool left, bool zero)
        {
            if (s.Length >= width) return s;
            char pad = zero ? '0' : ' ';
            return left ? s.PadRight(width) : s.PadLeft(width, pad);
        }

        // pad a numeric body that already has its own sign; zero-padding goes after the sign
        static string PadNum(string body, int width, bool left, bool zero, bool plus, bool space)
        {
            string sign = "";
            if (body.Length > 0 && (body[0] == '-' || body[0] == '+')) { sign = body[0].ToString(); body = body.Substring(1); }
            else if (plus) sign = "+";
            else if (space) sign = " ";
            string s = sign + body;
            if (s.Length >= width) return s;
            if (left) return s.PadRight(width);
            if (zero) return sign + body.PadLeft(width - sign.Length, '0');
            return s.PadLeft(width);
        }

        static string FmtInt(long v, int width, int prec, bool left, bool zero, bool plus, bool space)
        {
            bool neg = v < 0;
            ulong mag = neg ? (ulong)(-v) : (ulong)v;
            string digits = mag.ToString(INV);
            if (prec >= 0) { zero = false; if (digits.Length < prec) digits = digits.PadLeft(prec, '0'); if (prec == 0 && v == 0) digits = ""; }
            string sign = neg ? "-" : (plus ? "+" : (space ? " " : ""));
            return PadNum(sign + digits, width, left, zero, false, false);
        }

        // %d/%i: require an integer-valued double in signed 64-bit range
        static long IntArgS(double d)
        {
            if (d != Math.Floor(d) || double.IsInfinity(d) || double.IsNaN(d))
                throw Err("bad argument to 'format' (number has no integer representation)");
            if (d < -9223372036854775808.0 || d >= 9223372036854775808.0)
                throw Err("bad argument to 'format' (number has no integer representation)");
            return (long)d;
        }

        // %x/%X/%o/%u: require an integer-valued double in unsigned 64-bit range
        static ulong IntArgU(double d)
        {
            if (d != Math.Floor(d) || double.IsInfinity(d) || double.IsNaN(d))
                throw Err("bad argument to 'format' (number has no integer representation)");
            if (d < 0 || d >= 18446744073709551616.0)
                throw Err("bad argument to 'format' (number has no integer representation)");
            return d >= 9223372036854775808.0 ? (ulong)d : (ulong)(long)d;
        }

        static string FmtBase(ulong u, int b, bool upper, int width, int prec, bool left, bool zero, bool alt, string prefix)
        {
            string digits = b == 16 ? u.ToString(upper ? "X" : "x", INV) : (b == 8 ? ToOctal(u) : u.ToString(INV));
            if (prec >= 0) { zero = false; if (digits.Length < prec) digits = digits.PadLeft(prec, '0'); if (prec == 0 && u == 0) digits = ""; }
            string pre = (alt && u != 0) ? (b == 8 ? "0" : prefix) : "";
            string s = pre + digits;
            if (s.Length >= width) return s;
            if (left) return s.PadRight(width);
            if (zero) return pre + digits.PadLeft(width - pre.Length, '0');
            return s.PadLeft(width);
        }

        static string ToOctal(ulong u)
        {
            if (u == 0) return "0";
            var sb = new StringBuilder();
            while (u > 0) { sb.Insert(0, (char)('0' + (int)(u & 7))); u >>= 3; }
            return sb.ToString();
        }

        static string FmtF(double d, int prec, bool upper)
        {
            if (double.IsNaN(d)) return upper ? "NAN" : "nan";
            if (double.IsInfinity(d)) return (d < 0 ? "-" : "") + (upper ? "INF" : "inf");
            return d.ToString("F" + prec, INV);
        }

        static string FmtE(double d, int prec, bool upper)
        {
            if (double.IsNaN(d)) return upper ? "NAN" : "nan";
            if (double.IsInfinity(d)) return (d < 0 ? "-" : "") + (upper ? "INF" : "inf");
            bool neg = d < 0 || (d == 0 && 1 / d < 0);
            d = Math.Abs(d);
            int exp = 0;
            if (d != 0)
            {
                exp = (int)Math.Floor(Math.Log10(d));
                double mant = d / Math.Pow(10, exp);
                // rounding may bump mantissa to 10
                string test = mant.ToString("F" + prec, INV);
                if (test.StartsWith("10")) { exp++; mant = d / Math.Pow(10, exp); }
            }
            double m = d == 0 ? 0 : d / Math.Pow(10, exp);
            string mantStr = m.ToString("F" + prec, INV);
            char e = upper ? 'E' : 'e';
            string es = (exp < 0 ? "-" : "+") + Math.Abs(exp).ToString(INV).PadLeft(2, '0');
            return (neg ? "-" : "") + mantStr + e + es;
        }

        static string FmtG(double d, int P, bool upper, bool alt)
        {
            if (double.IsNaN(d)) return upper ? "NAN" : "nan";
            if (double.IsInfinity(d)) return (d < 0 ? "-" : "") + (upper ? "INF" : "inf");
            if (d == 0) return alt ? "0." + new string('0', P - 1) : "0";
            bool neg = d < 0;
            double a = Math.Abs(d);
            int exp = (int)Math.Floor(Math.Log10(a));
            // round to P significant digits to settle the exponent
            double rounded = double.Parse(a.ToString("E" + (P - 1), INV), INV);
            exp = (int)Math.Floor(Math.Log10(rounded));
            string body;
            if (exp < -4 || exp >= P)
            {
                body = FmtE(a, P - 1, upper);
                if (!alt) body = StripG(body, upper);
            }
            else
            {
                int fp = P - 1 - exp;
                if (fp < 0) fp = 0;
                body = a.ToString("F" + fp, INV);
                if (!alt) body = StripG(body, upper);
            }
            return (neg ? "-" : "") + body;
        }

        // strip trailing zeros in the fractional part (and a dangling '.') for %g
        static string StripG(string s, bool upper)
        {
            char e = upper ? 'E' : 'e';
            int ei = s.IndexOf(e);
            string mant = ei >= 0 ? s.Substring(0, ei) : s;
            string exp = ei >= 0 ? s.Substring(ei) : "";
            if (mant.IndexOf('.') >= 0)
            {
                mant = mant.TrimEnd('0');
                if (mant.EndsWith(".")) mant = mant.Substring(0, mant.Length - 1);
            }
            return mant + exp;
        }
    }
}
