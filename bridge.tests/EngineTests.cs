using System;
using Xunit;
using LuaBridge;

namespace LuaBridge.Tests
{
    public class FormatTests
    {
        public FormatTests() => MockHost.Ensure();

        static string F(string fmt, params object[] args)
        {
            var a = new object[args.Length + 1];
            a[0] = fmt;
            Array.Copy(args, 0, a, 1, args.Length);
            return (string)Engine.Format(a)[0];
        }

        [Theory]
        [InlineData("%d", 42.0, "42")]
        [InlineData("%5d", 42.0, "   42")]
        [InlineData("%-5d", 42.0, "42   ")]
        [InlineData("%05d", 42.0, "00042")]
        [InlineData("%+d", 42.0, "+42")]
        [InlineData("% d", 42.0, " 42")]
        [InlineData("%d", -7.0, "-7")]
        public void Integers(string fmt, double v, string expect) => Assert.Equal(expect, F(fmt, v));

        [Theory]
        [InlineData("%x", 255.0, "ff")]
        [InlineData("%X", 255.0, "FF")]
        [InlineData("%#x", 255.0, "0xff")]
        [InlineData("%08x", 255.0, "000000ff")]
        [InlineData("%o", 8.0, "10")]
        public void Hex(string fmt, double v, string expect) => Assert.Equal(expect, F(fmt, v));

        [Theory]
        [InlineData("%f", 3.5, "3.500000")]
        [InlineData("%.2f", 3.14159, "3.14")]
        [InlineData("%8.2f", 3.14159, "    3.14")]
        [InlineData("%-8.2f", 3.14159, "3.14    ")]
        [InlineData("%+.1f", 3.5, "+3.5")]
        [InlineData("%e", 31415.9, "3.141590e+04")]
        [InlineData("%.2e", 31415.9, "3.14e+04")]
        [InlineData("%g", 100000.0, "100000")]
        [InlineData("%g", 1000000.0, "1e+06")]
        [InlineData("%g", 0.0001, "0.0001")]
        [InlineData("%.3g", 3.14159, "3.14")]
        public void Floats(string fmt, double v, string expect) => Assert.Equal(expect, F(fmt, v));

        [Theory]
        [InlineData("%s", "hi", "hi")]
        [InlineData("%10s", "hi", "        hi")]
        [InlineData("%-10s", "hi", "hi        ")]
        [InlineData("%.3s", "hello", "hel")]
        public void Strings(string fmt, string v, string expect) => Assert.Equal(expect, F(fmt, v));

        [Fact] public void StringOfNil() => Assert.Equal("nil", F("%s", new object[] { null }));
        [Fact] public void StringOfBool() => Assert.Equal("true", F("%s", true));
        [Fact] public void Char() => Assert.Equal("HI!", F("%c%c%c", 72.0, 73.0, 33.0));
        [Fact] public void Percent() => Assert.Equal("50%", F("%d%%", 50.0));
        [Fact] public void Mixed() => Assert.Equal("a=1 b=2.5", F("a=%d b=%.1f", 1.0, 2.5));

        // large/unsigned values (full uint64 range)
        [Fact] public void HexUnsignedLarge() => Assert.Equal("8000000000000000", F("%x", 9223372036854775808.0));
        [Fact] public void HexMax() => Assert.Equal("fffffffffffff800", F("%x", 18446744073709549568.0));

        // Lua scanformat / argument errors
        [Fact] public void TooLongWidth() => Assert.ThrowsAny<Exception>(() => F("%100.3d", 1.0));
        [Fact] public void InvalidOption() => Assert.ThrowsAny<Exception>(() => F("%t", 1.0));
        [Fact] public void NoValue() => Assert.ThrowsAny<Exception>(() => F("%d %d", 1.0));
        [Fact] public void NegativeUnsigned() => Assert.ThrowsAny<Exception>(() => F("%x", -1.0));
        [Fact] public void IntOutOfRange() => Assert.ThrowsAny<Exception>(() => F("%d", 9223372036854775808.0));

        // %q falls back to the interpreter (still produces a valid quoted literal)
        [Fact]
        public void QuoteFallsBack()
        {
            string r = F("%q", "a\nb");
            Assert.StartsWith("\"", r);
            Assert.Contains("a", r);
        }
    }

    public class NumberTests
    {
        [Theory]
        [InlineData("42", 42.0)]
        [InlineData("  -3.5 ", -3.5)]
        [InlineData("0xa", 10.0)]
        [InlineData("0xff", 255.0)]
        [InlineData("-0x10", -16.0)]
        [InlineData("0x1p4", 16.0)]
        [InlineData("0x1.8p1", 3.0)]
        [InlineData("1e3", 1000.0)]
        public void Parses(string s, double expect) => Assert.Equal(expect, (double)Engine.Str2Num(s));

        [Theory]
        [InlineData("inf")]
        [InlineData("nan")]
        [InlineData("abc")]
        [InlineData("")]
        [InlineData("0x")]
        public void Rejects(string s) => Assert.Null(Engine.Str2Num(s));

        [Theory]
        [InlineData("ff", 16.0, 255.0)]
        [InlineData("11", 2.0, 3.0)]
        [InlineData("z", 36.0, 35.0)]
        [InlineData("-10", 16.0, -16.0)]
        public void Base(string s, double b, double expect) => Assert.Equal(expect, (double)Engine.Str2NumBase(s, b));
    }
}
