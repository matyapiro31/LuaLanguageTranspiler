using System;
using System.Threading;

namespace LuaBridge
{
    // Thread-based coroutines: each coroutine runs on its own thread so a yield
    // can suspend an arbitrarily deep (AOT-compiled) call stack. Only one thread
    // runs at a time — resume/yield hand off via semaphores (cooperative).
    public sealed class Coro
    {
        public object Body;                 // the host Lua.Closure
        public Thread Thread;
        public readonly SemaphoreSlim ResumeSig = new SemaphoreSlim(0, 1);
        public readonly SemaphoreSlim YieldSig = new SemaphoreSlim(0, 1);
        public object[] Transfer;           // args in / values out
        public string Status = "suspended"; // suspended | running | normal | dead
        public object ErrVal;               // set when the body errored
        public bool HasError;
        public bool Started;
    }

    public static partial class Engine
    {
        [ThreadStatic] static Coro current;
        // depth of host "C" calls that invoke Lua back (e.g. table.sort comparator);
        // yielding while inside one is forbidden, as in real Lua.
        [ThreadStatic] static int cDepth;
        public static void EnterC() { cDepth++; }
        public static void LeaveC() { cDepth--; }
        // represents the main thread (itself a coroutine in Lua)
        static readonly Coro mainCoro = new Coro { Status = "running", Started = true };

        public static object CoCreate(object body)
        {
            return new Coro { Body = body };
        }

        public static string Status(object co)
        {
            return ((Coro)co).Status;
        }

        public static bool IsYieldable() => current != null;

        public static object[] Running()
        {
            // returns {runningCoroutine, isMain}; the main thread is itself a coroutine
            if (current == null) return new object[] { mainCoro, true };
            return new object[] { current, false };
        }

        // Nested-resume depth guard: real Lua caps nested calls (LUAI_MAXCCALLS)
        // and raises "stack overflow"; without this, mutual coroutine recursion
        // (create+resume in a loop) would spawn threads forever and hang.
        static int resumeDepth;
        const int MaxResumeDepth = 200;

        public static object[] Resume(object coObj, object[] args)
        {
            var co = (Coro)coObj;
            if (co.Status == "dead")
                return new object[] { false, "cannot resume dead coroutine" };
            if (co.Status != "suspended")
                return new object[] { false, "cannot resume non-suspended coroutine" };
            if (resumeDepth >= MaxResumeDepth)
                return new object[] { false, "stack overflow" };
            resumeDepth++;
            try { return ResumeInner(co, args); }
            finally { resumeDepth--; }
        }

        static object[] ResumeInner(Coro co, object[] args)
        {
            var prev = current;
            if (prev != null) prev.Status = "normal";
            co.Status = "running";
            co.Transfer = args ?? Empty;

            if (!co.Started)
            {
                co.Started = true;
                co.Thread = new Thread(() =>
                {
                    current = co;
                    try
                    {
                        var startArgs = co.Transfer;
                        var callArgs = new object[startArgs.Length + 1];
                        callArgs[0] = co.Body;
                        Array.Copy(startArgs, 0, callArgs, 1, startArgs.Length);
                        co.Transfer = H(4, callArgs);   // run body via host "call"
                    }
                    catch (Exception e)
                    {
                        co.HasError = true;
                        var ev = H(8, new object[] { e });   // exception -> Lua value
                        co.ErrVal = ev.Length > 0 ? ev[0] : null;
                        co.Transfer = Empty;
                    }
                    co.Status = "dead";
                    co.YieldSig.Release();
                })
                { IsBackground = true };
                co.Thread.Start();
            }
            else
            {
                co.ResumeSig.Release();
            }

            co.YieldSig.Wait();   // block until the coroutine yields or finishes

            current = prev;
            if (prev != null) prev.Status = "running";

            if (co.HasError)
            {
                co.HasError = false;
                return new object[] { false, co.ErrVal };
            }
            return Cons(true, co.Transfer ?? Empty);
        }

        public static object[] Yield(object[] args)
        {
            var co = current;
            if (co == null)
                throw new InvalidOperationException("attempt to yield from outside a coroutine");
            if (cDepth > 0)
                throw new InvalidOperationException("attempt to yield across a C-call boundary");
            co.Transfer = args ?? Empty;
            co.Status = "suspended";
            co.YieldSig.Release();
            co.ResumeSig.Wait();
            co.Status = "running";
            return co.Transfer ?? Empty;
        }

        // coroutine.wrap(f): a function that resumes, returning values or re-raising.
        public static object Wrap(object body)
        {
            var co = (Coro)CoCreate(body);
            Func<object[], object[]> f = (args) =>
            {
                var r = Resume(co, args);
                bool ok = r.Length > 0 && r[0] is bool b && b;
                if (!ok)
                {
                    object err = r.Length > 1 ? r[1] : null;
                    H(9, new object[] { err });   // raise a Lua error in the host
                    return Empty;              // unreachable
                }
                // strip the leading "true"
                var outp = new object[r.Length - 1];
                Array.Copy(r, 1, outp, 0, outp.Length);
                return outp;
            };
            return H(5, new object[] { f })[0];   // makeclosure
        }

        static object[] Cons(object head, object[] tail)
        {
            var r = new object[tail.Length + 1];
            r[0] = head;
            Array.Copy(tail, 0, r, 1, tail.Length);
            return r;
        }

    }
}
