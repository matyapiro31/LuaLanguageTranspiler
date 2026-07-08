using System;
using System.Text;

namespace LuaBridge
{
    // Pure-C# Lua 5.4 utf8 library. Lua strings are byte sequences (each char in
    // our value model is a byte 0-255), so these operate on the UTF-8 bytes
    // directly and need no interpreter (works in release/AOT).
    public static partial class Engine
    {
        public const string Utf8Pattern = "[\0-\x7F\xC2-\xFD][\x80-\xBF]*";
        public static string Utf8CharpatternGet() => Utf8Pattern;

        static void EncodeUtf8(StringBuilder sb, long cp)
        {
            if (cp < 0x80) sb.Append((char)cp);
            else if (cp < 0x800)
            {
                sb.Append((char)(0xC0 | (cp >> 6)));
                sb.Append((char)(0x80 | (cp & 0x3F)));
            }
            else if (cp < 0x10000)
            {
                sb.Append((char)(0xE0 | (cp >> 12)));
                sb.Append((char)(0x80 | ((cp >> 6) & 0x3F)));
                sb.Append((char)(0x80 | (cp & 0x3F)));
            }
            else
            {
                sb.Append((char)(0xF0 | (cp >> 18)));
                sb.Append((char)(0x80 | ((cp >> 12) & 0x3F)));
                sb.Append((char)(0x80 | ((cp >> 6) & 0x3F)));
                sb.Append((char)(0x80 | (cp & 0x3F)));
            }
        }

        // decode one codepoint at byte index p (0-based); returns the next index, or
        // -1 on a malformed sequence. cp is set to the decoded value.
        static int DecodeUtf8(string s, int p, out long cp)
        {
            cp = 0;
            if (p >= s.Length) return -1;
            int c = s[p] & 0xFF;
            int len, val;
            if (c < 0x80) { cp = c; return p + 1; }
            else if (c >= 0xC0 && c < 0xE0) { len = 2; val = c & 0x1F; }
            else if (c >= 0xE0 && c < 0xF0) { len = 3; val = c & 0x0F; }
            else if (c >= 0xF0 && c < 0xF8) { len = 4; val = c & 0x07; }
            else return -1;
            for (int k = 1; k < len; k++)
            {
                if (p + k >= s.Length) return -1;
                int cc = s[p + k] & 0xFF;
                if (cc < 0x80 || cc >= 0xC0) return -1;
                val = (val << 6) | (cc & 0x3F);
            }
            cp = val;
            return p + len;
        }

        // 1-based, possibly-negative Lua index -> 0-based byte index
        static int RelIndex(int i, int len) => i >= 0 ? i - 1 : len + i;

        public static object[] Utf8Char(object[] args)
        {
            var sb = new StringBuilder();
            for (int k = 0; k < args.Length; k++) EncodeUtf8(sb, (long)NumArg(args[k]));
            return new object[] { sb.ToString() };
        }

        static string SArg(object[] a, int k) => k < a.Length ? HostStr(a[k]) : "";
        static int IArg(object[] a, int k, int def) =>
            k < a.Length && a[k] != null ? (int)NumArg(a[k]) : def;

        // utf8.codepoint(s [, i [, j]])
        public static object[] Utf8Codepoint(object[] args)
        {
            string s = SArg(args, 0);
            int i = IArg(args, 1, 1);
            int j = IArg(args, 2, i);
            int a = RelIndex(i, s.Length), b = RelIndex(j, s.Length);
            var outp = new System.Collections.Generic.List<object>();
            int p = a;
            while (p <= b && p < s.Length)
            {
                int next = DecodeUtf8(s, p, out long cp);
                if (next < 0) throw new InvalidOperationException("invalid UTF-8 code");
                outp.Add((double)cp);
                p = next;
            }
            return outp.ToArray();
        }

        // utf8.len(s [, i [, j]]) -> count | (nil, firstBadBytePos)
        public static object[] Utf8Len(object[] args)
        {
            string s = SArg(args, 0);
            int i = IArg(args, 1, 1);
            int j = IArg(args, 2, -1);
            int a = RelIndex(i, s.Length);
            int b = j >= 0 ? j - 1 : s.Length + j;   // j default -1 => last byte
            int count = 0, p = a;
            while (p <= b && p < s.Length)
            {
                int next = DecodeUtf8(s, p, out _);
                if (next < 0) return new object[] { null, (double)(p + 1) };
                count++;
                p = next;
            }
            return new object[] { (double)count };
        }

        // utf8.offset(s, n [, i]) -> byte position of the n-th char from i
        public static object[] Utf8Offset(object[] args)
        {
            string s = SArg(args, 0);
            int n = IArg(args, 1, 0);
            bool iGiven = args.Length > 2 && args[2] != null;
            int i = IArg(args, 2, 1);
            int len = s.Length;
            int p = iGiven ? RelIndex(i, len) : (n >= 0 ? 0 : len);
            if (n > 0)
            {
                n--;
                while (n > 0 && p < len)
                {
                    p++;
                    while (p < len && (s[p] & 0xC0) == 0x80) p++;   // skip continuation bytes
                    n--;
                }
                if (n > 0) return new object[] { null };
                return new object[] { (double)(p + 1) };
            }
            else if (n < 0)
            {
                while (n < 0 && p > 0)
                {
                    p--;
                    while (p > 0 && (s[p] & 0xC0) == 0x80) p--;
                    n++;
                }
                if (n < 0) return new object[] { null };
                return new object[] { (double)(p + 1) };
            }
            else // n == 0: back up to the start of the char containing position i
            {
                while (p > 0 && (s[p] & 0xC0) == 0x80) p--;
                return new object[] { (double)(p + 1) };
            }
        }

        // utf8.codes(s) iterator: returns the next (bytePos, codepoint) pair.
        public static object[] Utf8Codes(object[] args)
        {
            string s = SArg(args, 0);
            Func<object[], object[]> iter = (a) =>
            {
                // a = {s, prevPos}; advance from the previous codepoint's start
                int prev = a.Length > 1 && a[1] is double d ? (int)d : 0;
                int p;
                if (prev == 0) p = 0;
                else
                {
                    int n = DecodeUtf8(s, prev - 1, out _);
                    if (n < 0) throw new InvalidOperationException("invalid UTF-8 code");
                    p = n;
                }
                if (p >= s.Length) return Empty;
                int next = DecodeUtf8(s, p, out long cp);
                if (next < 0) throw new InvalidOperationException("invalid UTF-8 code");
                return new object[] { (double)(p + 1), (double)cp };
            };
            return new object[] { Host(5, new object[] { iter })[0], s, (double)0 };
        }
    }
}
