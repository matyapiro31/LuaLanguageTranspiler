using System;
using System.IO;
using System.Text;

namespace LuaBridge
{
    // A Lua file handle. Flows through the host runtime as an opaque object
    // (type() == "userdata"); methods are reached via the "userdata" type
    // metatable whose __index is the file-method table.
    public sealed class LuaFile
    {
        public Stream Stream;
        public StreamReader R;
        public StreamWriter W;
        public bool Std;       // console-backed; never actually closed
        public bool Closed;
        public bool LineBuffered;   // setvbuf("line"): flush after a newline
        public bool DeleteOnClose;  // io.tmpfile(): remove the backing file on close
        public System.Diagnostics.Process Proc;   // io.popen(): the child process
        public string Path;

        public override string ToString() =>
            Closed ? "file (closed)" : "file (0x" + GetHashCode().ToString("x8") + ")";

        // Lua relies on the GC to close handles that go out of scope. Releasing the
        // OS handle here lets a later os.rename/os.remove succeed on Windows.
        ~LuaFile()
        {
            if (Std || Closed) return;
            try { W?.Flush(); W?.Dispose(); R?.Dispose(); Stream?.Dispose(); } catch { }
        }
    }

    public static partial class Engine
    {
        static LuaFile _stdout, _stdin, _stderr, _curOut, _curIn;

        // Lua strings are byte sequences; use Latin1 so each byte maps 1:1 to a
        // char and file offsets line up with string lengths (byte-accurate I/O).
        static readonly Encoding Bytes = Encoding.Latin1;

        // Track open handles weakly so the GC can still reclaim them, but we can
        // also force-close any survivors before a rename/remove. Our compiled
        // locals stay alive for the whole chunk, so a handle Lua would have GC'd
        // at scope exit can still be holding an OS lock; this bridges that gap.
        static readonly System.Collections.Generic.List<WeakReference<LuaFile>> _open
            = new System.Collections.Generic.List<WeakReference<LuaFile>>();

        static void TrackOpen(LuaFile f) { lock (_open) _open.Add(new WeakReference<LuaFile>(f)); }

        static void CloseHandlesFor(string path)
        {
            string norm;
            try { norm = Path.GetFullPath(path); } catch { norm = path; }
            lock (_open)
            {
                for (int i = _open.Count - 1; i >= 0; i--)
                {
                    if (!_open[i].TryGetTarget(out var f)) { _open.RemoveAt(i); continue; }
                    if (f.Closed || f.Std) continue;
                    string fp;
                    try { fp = f.Path == null ? null : Path.GetFullPath(f.Path); } catch { fp = f.Path; }
                    if (fp == norm)
                    {
                        try { f.W?.Flush(); f.W?.Dispose(); f.R?.Dispose(); f.Stream?.Dispose(); } catch { }
                        f.Closed = true;
                    }
                }
            }
        }

        static LuaFile Stdout() => _stdout ??= new LuaFile { Std = true };
        static LuaFile Stderr() => _stderr ??= new LuaFile { Std = true };
        static LuaFile Stdin() => _stdin ??= new LuaFile { R = new StreamReader(Console.OpenStandardInput(), Bytes), Std = true };

        public static object IoStdout() => Stdout();
        public static object IoStderr() => Stderr();
        public static object IoStdin() => Stdin();

        // open(name, mode) -> file | (nil, msg, errno)
        public static object[] IoOpen(string name, string mode)
        {
            string rawMode = mode ?? "r";
            // a single trailing 'b' (binary flag) is allowed and ignored; it must
            // come last — "rb" / "r+b" are valid, "rb+" / "b" are not.
            string core = rawMode.EndsWith("b") ? rawMode.Substring(0, rawMode.Length - 1) : rawMode;
            if (core != "r" && core != "w" && core != "a" &&
                core != "r+" && core != "w+" && core != "a+")
                throw new InvalidOperationException(
                    "bad argument #2 to 'open' (invalid mode '" + rawMode + "')");
            mode = core;
            try
            {
                // FileShare.ReadWrite so a file may be opened again before the
                // previous handle is closed (matches C runtime behaviour).
                const FileShare share = FileShare.ReadWrite;
                var f = new LuaFile { Path = name };
                switch (mode)
                {
                    case "r":
                        f.Stream = new FileStream(name, FileMode.Open, FileAccess.Read, share);
                        f.R = new StreamReader(f.Stream, Bytes);
                        break;
                    case "w":
                        f.Stream = new FileStream(name, FileMode.Create, FileAccess.Write, share);
                        f.W = new StreamWriter(f.Stream, Bytes);
                        break;
                    case "a":
                        f.Stream = new FileStream(name, FileMode.Append, FileAccess.Write, share);
                        f.W = new StreamWriter(f.Stream, Bytes);
                        break;
                    case "r+":
                        f.Stream = new FileStream(name, FileMode.Open, FileAccess.ReadWrite, share);
                        f.R = new StreamReader(f.Stream, Bytes); f.W = new StreamWriter(f.Stream, Bytes);
                        break;
                    case "w+":
                        f.Stream = new FileStream(name, FileMode.Create, FileAccess.ReadWrite, share);
                        f.R = new StreamReader(f.Stream, Bytes); f.W = new StreamWriter(f.Stream, Bytes);
                        break;
                    case "a+":
                        // .NET forbids FileMode.Append with ReadWrite; emulate by
                        // opening read/write and seeking to the end for appends.
                        f.Stream = new FileStream(name, FileMode.OpenOrCreate, FileAccess.ReadWrite, share);
                        f.Stream.Seek(0, SeekOrigin.End);
                        f.R = new StreamReader(f.Stream, Bytes); f.W = new StreamWriter(f.Stream, Bytes);
                        break;
                }
                TrackOpen(f);
                return new object[] { f };
            }
            catch (Exception e)
            {
                return new object[] { null, name + ": " + e.Message, 2.0 };
            }
        }

        static LuaFile AsFile(object o)
        {
            if (o is LuaFile f) return f;
            throw new InvalidOperationException("bad argument (file expected)");
        }

        public static object[] IoWriteFile(object fileObj, object[] args)
        {
            var f = AsFile(fileObj);
            if (f.Closed) throw new InvalidOperationException("attempt to use a closed file");
            // writing a read-only handle is a soft failure: (nil, msg, errno)
            if (!f.Std && f.W == null)
                return new object[] { null, "Bad file descriptor", 9.0 };
            for (int i = 0; i < args.Length; i++)
            {
                string s;
                if (args[i] is string ss) s = ss;
                else if (args[i] is double d) s = HostStr(d);
                else throw new InvalidOperationException("bad argument to 'write' (string expected)");
                WriteText(f, s);
            }
            return new object[] { fileObj };
        }

        static void WriteText(LuaFile f, string s)
        {
            if (f.Std) { (f == _stderr ? Console.Error : Console.Out).Write(s); }
            else
            {
                f.W.Write(s);
                if (f.LineBuffered && s.IndexOf('\n') >= 0) f.W.Flush();
            }
        }

        // file:setvbuf(mode [,size]) -> approximate C buffering with StreamWriter.
        // "no" flushes every write; "full" buffers until flush/close; "line" flushes
        // after a write that contains a newline.
        public static object[] FileSetvbuf(object fileObj, string mode)
        {
            var f = AsFile(fileObj);
            if (f.W != null)
            {
                f.LineBuffered = mode == "line";
                f.W.AutoFlush = mode == "no";
            }
            return new object[] { fileObj };
        }

        static void FlushFile(LuaFile f) { if (!f.Std) f.W?.Flush(); }

        public static object[] IoReadFile(object fileObj, object[] fmts)
        {
            var f = AsFile(fileObj);
            // reading a non-readable (write-only) handle is a soft failure:
            // (nil, msg, errno). The lines iterator turns this tuple into a raise.
            bool canRead = f.R != null || (f.Stream != null && f.Stream.CanRead);
            if (!canRead) return new object[] { null, "Bad file descriptor", 9.0 };
            // flush pending writes so reads on a read/write handle see them
            if (f.Stream != null && f.W != null) f.W.Flush();
            if (fmts.Length == 0) return new object[] { ReadOne(f, "l") };
            var outp = new object[fmts.Length];
            for (int i = 0; i < fmts.Length; i++) outp[i] = ReadOne(f, fmts[i]);
            return outp;
        }

        // one byte from the handle, or -1 at EOF (stream for files, reader for stdin)
        static int ReadByte(LuaFile f) => f.Stream != null ? f.Stream.ReadByte() : f.R.Read();
        static int PeekByte(LuaFile f)
        {
            if (f.Stream != null)
            {
                int b = f.Stream.ReadByte();
                if (b >= 0) f.Stream.Seek(-1, SeekOrigin.Current);
                return b;
            }
            return f.R.Peek();
        }

        static object ReadOne(LuaFile f, object fmt)
        {
            if (fmt is double dn)
            {
                int n = (int)dn;
                if (n == 0) return PeekByte(f) < 0 ? null : (object)"";
                var sb = new StringBuilder(n);
                for (int i = 0; i < n; i++)
                {
                    int b = ReadByte(f);
                    if (b < 0) break;
                    sb.Append((char)b);
                }
                return sb.Length == 0 ? null : (object)sb.ToString();
            }
            // Lua keys on the first letter after an optional '*' ("*all" == "*a").
            string raw = (fmt as string ?? "l");
            int fi = 0;
            while (fi < raw.Length && raw[fi] == '*') fi++;
            string fs = fi < raw.Length ? raw[fi].ToString() : "l";
            switch (fs)
            {
                case "a":
                    {
                        var sb = new StringBuilder();
                        int b;
                        while ((b = ReadByte(f)) >= 0) sb.Append((char)b);
                        return sb.ToString();   // "" at EOF, never nil
                    }
                case "n":
                    {
                        var sb = new StringBuilder();
                        int c;
                        while ((c = PeekByte(f)) >= 0 && char.IsWhiteSpace((char)c)) ReadByte(f);
                        while ((c = PeekByte(f)) >= 0 && !char.IsWhiteSpace((char)c)) sb.Append((char)ReadByte(f));
                        return Str2Num(sb.ToString());   // nil if not a number
                    }
                case "L":
                case "l":
                    {
                        var sb = new StringBuilder();
                        int b; bool any = false;
                        while ((b = ReadByte(f)) >= 0)
                        {
                            any = true;
                            if (b == '\n') { if (fs == "L") sb.Append('\n'); break; }
                            sb.Append((char)b);
                        }
                        if (!any) return null;   // EOF
                        return sb.ToString();
                    }
                default:
                    throw new InvalidOperationException("bad argument to 'read' (invalid format)");
            }
        }

        public static object[] IoClose(object fileObj)
        {
            var f = AsFile(fileObj);
            if (f.Std) return new object[] { null, "cannot close standard file" };
            if (f.Closed) throw new InvalidOperationException("attempt to use a closed file");
            f.W?.Flush(); f.W?.Dispose(); f.R?.Dispose(); f.Stream?.Dispose();
            f.Closed = true;
            if (f.DeleteOnClose && f.Path != null) { try { File.Delete(f.Path); } catch { } }
            if (f.Proc != null)
            {
                // a popen handle: wait and report the child's exit status
                try { f.Proc.WaitForExit(); int code = f.Proc.ExitCode; f.Proc.Dispose();
                      return new object[] { code == 0 ? (object)true : null, "exit", (double)code }; }
                catch { return new object[] { null, "exit", -1.0 }; }
            }
            return new object[] { true };
        }

        // io.output([file|name]) / io.input([file|name])
        public static object IoOutput(object arg)
        {
            if (arg == null) return _curOut ??= Stdout();
            if (arg is string name)
            {
                var r = IoOpen(name, "w");
                if (r[0] == null) throw new InvalidOperationException(r[1] as string);
                _curOut = (LuaFile)r[0];
            }
            else _curOut = AsFile(arg);
            return _curOut;
        }

        public static object IoInput(object arg)
        {
            if (arg == null) return _curIn ??= Stdin();
            if (arg is string name)
            {
                var r = IoOpen(name, "r");
                if (r[0] == null) throw new InvalidOperationException(r[1] as string);
                _curIn = (LuaFile)r[0];
            }
            else _curIn = AsFile(arg);
            return _curIn;
        }

        public static object[] IoWrite(object[] args)
        {
            var f = _curOut ??= Stdout();
            return IoWriteFile(f, args);
        }

        public static object[] IoRead(object[] args)
        {
            var f = _curIn ??= Stdin();
            return IoReadFile(f, args);
        }

        public static void IoFlush() => FlushFile(_curOut ??= Stdout());

        public static object[] FileFlush(object fileObj) { FlushFile(AsFile(fileObj)); return new object[] { fileObj }; }

        // file:seek([whence [, offset]]) -> position | (nil, msg)
        public static object[] FileSeek(object fileObj, string whence, double offset)
        {
            var f = AsFile(fileObj);
            if (f.Stream == null) return new object[] { null, "cannot seek this file" };
            try
            {
                if (f.W != null) f.W.Flush();
                long off = (long)offset;
                SeekOrigin origin = whence == "cur" ? SeekOrigin.Current
                                  : whence == "end" ? SeekOrigin.End : SeekOrigin.Begin;
                long pos = f.Stream.Seek(off, origin);
                if (f.R != null) f.R.DiscardBufferedData();
                return new object[] { (double)pos };
            }
            catch (Exception e) { return new object[] { null, e.Message }; }
        }

        public static string IoType(object o)
        {
            if (o is LuaFile f) return f.Closed ? "closed file" : "file";
            return null;
        }

        // lines iterator over a file (closes at EOF when opened by name)
        public static object IoLines(object target, object[] fmts, bool closeAtEof)
        {
            LuaFile f;
            bool autoClose = closeAtEof;
            if (target == null) { f = _curIn ??= Stdin(); autoClose = false; }
            else if (target is string name)
            {
                var r = IoOpen(name, "r");
                if (r[0] == null) throw new InvalidOperationException(r[1] as string);
                f = (LuaFile)r[0]; autoClose = true;
            }
            else f = AsFile(target);
            object[] useFmts = (fmts == null || fmts.Length == 0) ? new object[] { "l" } : fmts;
            Func<object[], object[]> iter = (a) =>
            {
                var res = IoReadFile(f, useFmts);
                if (res.Length == 0 || res[0] == null)
                {
                    // an error tuple (nil, msg, ...) is a real failure, not EOF
                    if (res.Length >= 2 && res[1] is string emsg)
                        throw new InvalidOperationException(emsg);
                    if (autoClose) IoClose(f);
                    return Empty;
                }
                return res;
            };
            return Host(5, new object[] { iter })[0];
        }

        // ---- os file ops ----
        public static string OsTmpname()
        {
            return Path.GetTempFileName();
        }

        // os.date([format [, time]]) -> formatted string or, for "*t"/"!*t", a table.
        public static object OsDate(string format, object timeArg)
        {
            format = format ?? "%c";
            bool utc = false;
            if (format.StartsWith("!")) { utc = true; format = format.Substring(1); }
            DateTime dt;
            if (timeArg is double secs)
            {
                var off = DateTimeOffset.FromUnixTimeSeconds((long)secs);
                dt = utc ? off.UtcDateTime : off.LocalDateTime;
            }
            else dt = utc ? DateTime.UtcNow : DateTime.Now;

            if (format == "*t")
            {
                object t = Host(2, Empty)[0];
                void Set(string k, object v) => Host(1, new object[] { t, k, v });
                Set("year", (double)dt.Year);
                Set("month", (double)dt.Month);
                Set("day", (double)dt.Day);
                Set("hour", (double)dt.Hour);
                Set("min", (double)dt.Minute);
                Set("sec", (double)dt.Second);
                Set("wday", (double)((int)dt.DayOfWeek + 1));  // Sunday=1
                Set("yday", (double)dt.DayOfYear);
                Set("isdst", false);
                return t;
            }

            var ci = System.Globalization.CultureInfo.InvariantCulture;
            const string baseValid = "aAbBcCdDeFgGhHIjmMnprRStTuUVwWxXyYzZ%";
            const string eValid = "cCxXyY";
            const string oValid = "deHImMSuUVwWy";
            var sb = new StringBuilder();
            for (int i = 0; i < format.Length; i++)
            {
                if (format[i] != '%') { sb.Append(format[i]); continue; }
                // validate the conversion specifier (Lua errors on unknown ones)
                if (i + 1 >= format.Length) throw new InvalidOperationException("invalid conversion specifier '%'");
                char c = format[++i];
                if (c == 'E' || c == 'O')
                {
                    char mod = c;
                    if (i + 1 >= format.Length) throw new InvalidOperationException("invalid conversion specifier '%" + mod + "'");
                    c = format[++i];
                    if ((mod == 'E' ? eValid : oValid).IndexOf(c) < 0)
                        throw new InvalidOperationException("invalid conversion specifier '%" + mod + c + "'");
                }
                else if (baseValid.IndexOf(c) < 0)
                {
                    throw new InvalidOperationException("invalid conversion specifier '%" + c + "'");
                }
                switch (c)
                {
                    case 'Y': sb.Append(dt.Year.ToString("D4", ci)); break;
                    case 'y': sb.Append((dt.Year % 100).ToString("D2", ci)); break;
                    case 'm': sb.Append(dt.Month.ToString("D2", ci)); break;
                    case 'd': sb.Append(dt.Day.ToString("D2", ci)); break;
                    case 'H': sb.Append(dt.Hour.ToString("D2", ci)); break;
                    case 'M': sb.Append(dt.Minute.ToString("D2", ci)); break;
                    case 'S': sb.Append(dt.Second.ToString("D2", ci)); break;
                    case 'p': sb.Append(dt.Hour < 12 ? "AM" : "PM"); break;
                    case 'A': sb.Append(ci.DateTimeFormat.GetDayName(dt.DayOfWeek)); break;
                    case 'a': sb.Append(ci.DateTimeFormat.GetAbbreviatedDayName(dt.DayOfWeek)); break;
                    case 'B': sb.Append(ci.DateTimeFormat.GetMonthName(dt.Month)); break;
                    case 'b': sb.Append(ci.DateTimeFormat.GetAbbreviatedMonthName(dt.Month)); break;
                    case 'j': sb.Append(dt.DayOfYear.ToString("D3", ci)); break;
                    case 'w': sb.Append(((int)dt.DayOfWeek).ToString(ci)); break;
                    case 'x': sb.Append(dt.ToString("MM/dd/yy", ci)); break;
                    case 'X': sb.Append(dt.ToString("HH:mm:ss", ci)); break;
                    case 'c': sb.Append(dt.ToString("ddd MMM d HH:mm:ss yyyy", ci)); break;
                    case '%': sb.Append('%'); break;
                    default: sb.Append('%'); sb.Append(c); break;
                }
            }
            return sb.ToString();
        }

        // os.time([table]) -> seconds since the epoch. With a table, build the time
        // from year/month/day (required) + optional hour(=12)/min/sec/isdst.
        public static double OsTime(object arg)
        {
            if (arg == null) return DateTimeOffset.UtcNow.ToUnixTimeSeconds();
            double Field(string k, double def, bool required)
            {
                var r = Host(0, new object[] { arg, k });
                object v = r.Length > 0 ? r[0] : null;
                if (v is double d) return d;
                if (required) throw new InvalidOperationException("field '" + k + "' missing in date table");
                return def;
            }
            int year = (int)Field("year", 0, true);
            int month = (int)Field("month", 0, true);
            int day = (int)Field("day", 0, true);
            int hour = (int)Field("hour", 12, false);
            int min = (int)Field("min", 0, false);
            int sec = (int)Field("sec", 0, false);
            // normalise out-of-range fields the way mktime does (via AddXxx)
            var dt = new DateTime(year, 1, 1, 0, 0, 0, DateTimeKind.Local)
                .AddMonths(month - 1).AddDays(day - 1).AddHours(hour).AddMinutes(min).AddSeconds(sec);
            return new DateTimeOffset(dt).ToUnixTimeSeconds();
        }

        // io.tmpfile(): an anonymous read/write temp file, removed when closed.
        public static object[] IoTmpfile()
        {
            string name = Path.GetTempFileName();
            var r = IoOpen(name, "w+");
            if (r[0] is LuaFile f) { f.DeleteOnClose = true; return new object[] { f }; }
            return r;
        }

        // io.popen(cmd [, mode]): run cmd through the shell, returning a file that
        // reads its stdout ("r", default) or writes its stdin ("w"). Closing the
        // file waits for the process and returns (ok, "exit", code) like os.execute.
        public static object[] IoPopen(string cmd, string mode)
        {
            mode = (mode ?? "r").Replace("b", "");
            bool read = mode != "w";
            try
            {
                bool win = Environment.OSVersion.Platform == PlatformID.Win32NT;
                var psi = new System.Diagnostics.ProcessStartInfo
                {
                    FileName = win ? "cmd.exe" : "/bin/sh",
                    UseShellExecute = false,
                    RedirectStandardOutput = read,
                    RedirectStandardInput = !read,
                };
                if (win) { psi.ArgumentList.Add("/c"); psi.ArgumentList.Add(cmd); }
                else { psi.ArgumentList.Add("-c"); psi.ArgumentList.Add(cmd); }
                var p = System.Diagnostics.Process.Start(psi);
                var f = new LuaFile { Proc = p, Path = cmd };
                if (read) { f.Stream = p.StandardOutput.BaseStream; f.R = new StreamReader(f.Stream, Bytes); }
                else { f.Stream = p.StandardInput.BaseStream; f.W = new StreamWriter(f.Stream, Bytes); }
                return new object[] { f };
            }
            catch (Exception e) { return new object[] { null, e.Message }; }
        }

        // os.execute([cmd]): no arg -> true (a shell is available); with a command
        // -> run it through the system shell and return (ok, "exit", code) where ok
        // is true on exit code 0, nil otherwise (Lua 5.2+ semantics).
        public static object[] OsExecute(string cmd)
        {
            if (cmd == null) return new object[] { true };
            try
            {
                bool win = Environment.OSVersion.Platform == PlatformID.Win32NT;
                var psi = new System.Diagnostics.ProcessStartInfo
                {
                    FileName = win ? "cmd.exe" : "/bin/sh",
                    UseShellExecute = false,
                };
                if (win) { psi.ArgumentList.Add("/c"); psi.ArgumentList.Add(cmd); }
                else { psi.ArgumentList.Add("-c"); psi.ArgumentList.Add(cmd); }
                using var p = System.Diagnostics.Process.Start(psi);
                p.WaitForExit();
                int code = p.ExitCode;
                return new object[] { code == 0 ? (object)true : null, "exit", (double)code };
            }
            catch (Exception e)
            {
                return new object[] { null, "exit", -1.0, e.Message };
            }
        }

        public static object[] OsRemove(string name)
        {
            CloseHandlesFor(name);
            // .NET's File.Delete is a no-op on a missing file; Lua reports an error
            if (!File.Exists(name) && !Directory.Exists(name))
                return new object[] { null, name + ": No such file or directory", 2.0 };
            try
            {
                if (Directory.Exists(name)) Directory.Delete(name);
                else File.Delete(name);
                return new object[] { true };
            }
            catch (Exception e) { return new object[] { null, name + ": " + e.Message }; }
        }

        public static object[] OsRename(string a, string b)
        {
            CloseHandlesFor(a); CloseHandlesFor(b);
            try { File.Move(a, b, true); return new object[] { true }; }
            catch (Exception e) { return new object[] { null, e.Message }; }
        }

        // loadfile(name): load a Lua source file into a closure (needs interpreter).
        // Returns {closure} or {nil, msg}; never raises on a missing/bad file.
        public static object[] LoadFile(string name) => LoadFileMode(name, null, null, false);

        // loadfile(name[, mode[, env]])
        public static object[] LoadFileMode(string name, string mode, object env, bool envGiven)
        {
            string src;
            try { src = ReadAllBytesLatin1(name); }
            catch (Exception e) { return new object[] { null, "cannot open " + name + ": " + e.Message }; }
            return LoadCore(src, "@" + name, mode, env, envGiven);
        }

        // read a file as a byte-accurate string (Latin1: 1 byte -> 1 char), so a
        // binary dump handle survives the round-trip regardless of its bytes.
        static string ReadAllBytesLatin1(string name)
        {
            var bytes = File.ReadAllBytes(name);
            return Bytes.GetString(bytes);
        }

        // dofile(name): load and run a Lua source file (needs the interpreter)
        public static object[] DoFile(string name)
        {
            string src;
            try { src = File.ReadAllText(name); }
            catch (Exception e) { throw new InvalidOperationException("cannot open " + name + ": " + e.Message); }
            var loaded = Load(src, "@" + name);
            if (loaded.Length >= 1 && loaded[0] == null)
                throw new InvalidOperationException(loaded.Length >= 2 ? loaded[1] as string : "load error");
            return Host(4, new object[] { loaded[0] });
        }
    }
}
