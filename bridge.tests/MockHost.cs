using System;
using System.Collections.Generic;
using System.Globalization;
using LuaBridge;

namespace LuaBridge.Tests
{
    // A minimal in-process host so Engine can run without the IL runtime.
    // Tables are plain Dictionaries; closures are Func<object[],object[]>.
    static class MockHost
    {
        sealed class Tab { public readonly Dictionary<object, object> H = new Dictionary<object, object>(); }

        static bool _inited;
        public static void Ensure()
        {
            if (_inited) return;
            Engine.Init(new Tab(), Dispatch);
            _inited = true;
        }

        static object[] One(object o) => new object[] { o };
        static readonly object[] None = Array.Empty<object>();

        static object[] Dispatch(int op, object[] a)
        {
            switch (op)
            {
                case 0: // rawget
                    return One(((Tab)a[0]).H.TryGetValue(Norm(a[1]), out var v) ? v : null);
                case 1: // rawset
                    if (a[2] == null) ((Tab)a[0]).H.Remove(Norm(a[1]));
                    else ((Tab)a[0]).H[Norm(a[1])] = a[2];
                    return None;
                case 2: // newtable
                    return One(new Tab());
                case 3: // iscallable
                    return One(a[0] is Func<object[], object[]>);
                case 4: // call
                    {
                        var fn = (Func<object[], object[]>)a[0];
                        var args = new object[a.Length - 1];
                        Array.Copy(a, 1, args, 0, args.Length);
                        return fn(args);
                    }
                case 5: // makeclosure (already a delegate here)
                    return One(a[0]);
                case 6: // istable
                    return One(a[0] is Tab);
                case 7: // tostr
                    return One(ToStr(a[0]));
                case 8: // errval (exception -> message)
                    return One(a[0] is Exception e ? e.Message : null);
                case 9: // raise
                    throw new InvalidOperationException(ToStr(a[0]));
                default:
                    return None;
            }
        }

        static object Norm(object k) =>
            (k is double d && d == 0) ? (object)0.0 : k;

        static string ToStr(object o)
        {
            if (o == null) return "nil";
            if (o is bool b) return b ? "true" : "false";
            if (o is string s) return s;
            if (o is double d)
            {
                if (d == Math.Floor(d) && !double.IsInfinity(d))
                    return ((long)d).ToString(CultureInfo.InvariantCulture);
                return d.ToString("G14", CultureInfo.InvariantCulture);
            }
            return o.ToString();
        }
    }
}
