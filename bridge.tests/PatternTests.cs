using System;
using Xunit;
using LuaBridge;

namespace LuaBridge.Tests
{
    public class PatternTests
    {
        public PatternTests() => MockHost.Ensure();

        static object[] Call(string fn, params object[] args) => Engine.StrCall(fn, args);

        [Fact]
        public void FindPlain()
        {
            var r = Call("find", "hello world", "world");
            Assert.Equal(7.0, r[0]);
            Assert.Equal(11.0, r[1]);
        }

        [Fact]
        public void FindPattern()
        {
            var r = Call("find", "abc123", "%d+");
            Assert.Equal(4.0, r[0]);
            Assert.Equal(6.0, r[1]);
        }

        [Fact]
        public void FindPlainFlagTruthyNumber()
        {
            // 4th arg = 1 (truthy) -> plain search of the literal "(.)"
            var r = Call("find", "alo(.)alo", "(.)", 1.0, 1.0);
            Assert.Equal(4.0, r[0]);
        }

        [Fact]
        public void FindNotFound() => Assert.Null(Call("find", "abc", "x")[0]);

        [Fact]
        public void MatchCaptures()
        {
            var r = Call("match", "key=val", "(%w+)=(%w+)");
            Assert.Equal("key", r[0]);
            Assert.Equal("val", r[1]);
        }

        [Fact]
        public void MatchWholeWhenNoCapture()
        {
            var r = Call("match", "  hi  ", "%S+");
            Assert.Equal("hi", r[0]);
        }

        [Fact]
        public void MatchAnchoredTrim()
        {
            var r = Call("match", "  trim me  ", "^%s*(.-)%s*$");
            Assert.Equal("trim me", r[0]);
        }

        [Fact]
        public void GsubString()
        {
            var r = Call("gsub", "hello", "l", "L");
            Assert.Equal("heLLo", r[0]);
            Assert.Equal(2.0, r[1]);
        }

        [Fact]
        public void GsubCaptureRef()
        {
            var r = Call("gsub", "hello", "(l+)", "[%1]");
            Assert.Equal("he[ll]o", r[0]);
        }

        [Fact]
        public void GsubFunction()
        {
            Func<object[], object[]> f = a => new object[] { "<" + a[0] + ">" };
            var r = Call("gsub", "a1b2", "%d", f);
            Assert.Equal("a<1>b<2>", r[0]);
        }

        [Fact]
        public void GsubFunctionNilKeepsOriginal()
        {
            Func<object[], object[]> f = a => new object[] { null };  // nil -> keep match
            var r = Call("gsub", "abc", "%a", f);
            Assert.Equal("abc", r[0]);
        }

        [Fact]
        public void GsubMax()
        {
            var r = Call("gsub", "aaaa", "a", "b", 2.0);
            Assert.Equal("bbaa", r[0]);
            Assert.Equal(2.0, r[1]);
        }

        [Fact]
        public void GmatchIterates()
        {
            var it = (Func<object[], object[]>)Call("gmatch", "a,bb,ccc", "[^,]+")[0];
            Assert.Equal("a", it(Engine_Empty)[0]);
            Assert.Equal("bb", it(Engine_Empty)[0]);
            Assert.Equal("ccc", it(Engine_Empty)[0]);
            Assert.Empty(it(Engine_Empty));   // exhausted
        }

        [Fact]
        public void BalancedMatch()
        {
            var r = Call("find", "(foo(bar))baz", "%b()");
            Assert.Equal(1.0, r[0]);
            Assert.Equal(10.0, r[1]);
        }

        [Fact]
        public void Frontier()
        {
            var r = Call("match", "THE (quick) fox", "%f[%a]%a+");
            Assert.Equal("THE", r[0]);
        }

        static readonly object[] Engine_Empty = Array.Empty<object>();
    }
}
