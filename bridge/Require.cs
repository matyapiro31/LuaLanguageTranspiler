using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;

namespace LuaBridge
{
    // require() for *compiled* Lua modules: load a sibling <name>.dll (produced by
    // the transpiler), run its chunk once, cache and return its module value.
    // Sub-package names like "a.b.c" resolve to a.b.c.dll or a/b/c.dll.
    public static partial class Engine
    {
        static readonly Dictionary<string, ModuleInfo> modules = new Dictionary<string, ModuleInfo>();

        // debug/introspection accessors (for tooling and future features)
        public static ModuleInfo GetModuleInfo(string name) =>
            modules.TryGetValue(name, out var m) ? m : null;
        public static IReadOnlyDictionary<string, ModuleInfo> Modules => modules;

        // The package table is captured ONCE (like real Lua, whose searchers hold it
        // as an upvalue): replacing the global `package` must not affect require.
        static object _pkgTable;
        static object Pkg()
        {
            if (_pkgTable == null)
            {
                var r = Host(0, new object[] { GlobalTable, "package" });
                _pkgTable = r.Length > 0 ? r[0] : null;
            }
            return _pkgTable;
        }

        static object RawGet(object t, object k)
        {
            var r = Host(0, new object[] { t, k });
            return r.Length > 0 ? r[0] : null;
        }
        static void RawSet(object t, object k, object v) => Host(1, new object[] { t, k, v });
        static bool Truthy(object v) => v != null && !(v is bool b && !b);

        // package.config, first char = directory separator. We use '/' (works on
        // Windows .NET too, and the stock test suite assumes it).
        public static string PkgConfig() => "/\n;\n?\n!\n-\n";

        // package.loadlib: dynamic C libraries are unsupported in this runtime.
        // (nil, msg, "absent") is Lua's "system doesn't support dynamic libs" reply.
        public static object[] PkgLoadlib() =>
            new object[] { null, "dynamic libraries not enabled", "absent" };

        // package.searchpath(name, path [, sep [, rep]])
        public static object[] PkgSearchPath(string name, object pathO, string sep, string rep)
        {
            if (!(pathO is string path))
                throw new InvalidOperationException("bad argument #2 to 'searchpath' (string expected)");
            var (found, msg) = SearchPathCore(name, path, sep ?? ".", rep ?? "/");
            return found != null ? new object[] { found } : new object[] { null, msg };
        }

        // sep occurrences in name are replaced by rep (plain text); each ';'-separated
        // template in path has its '?' replaced by the result; first existing file wins.
        static (string, string) SearchPathCore(string name, string path, string sep, string rep)
        {
            if (!string.IsNullOrEmpty(sep)) name = name.Replace(sep, rep);
            var sb = new System.Text.StringBuilder();
            foreach (var tmpl in path.Split(';'))
            {
                string file = tmpl.Replace("?", name);
                bool ok = false;
                try { ok = file.Length > 0 && File.Exists(file); } catch { }
                if (ok) return (file, null);
                sb.Append("\n\tno file '").Append(file).Append('\'');
            }
            return (null, sb.ToString());
        }

        public static object[] Require(string name)
        {
            object pkg = Pkg();
            object loaded = pkg != null ? RawGet(pkg, "loaded") : null;

            // 1) already loaded? (truthiness, so a stored `false` reloads, like Lua)
            object cached = loaded != null ? RawGet(loaded, name) : null;
            if (Truthy(cached))
            {
                if (modules.TryGetValue(name, out var mi0)) mi0.LoadCount++;
                return new object[] { cached };
            }

            object val = null;          // loader result (may legitimately be false/nil)
            string source = null;       // where it came from (for moduleinfo)
            string assembly = null;
            var tried = new System.Text.StringBuilder();

            // 2) package.preload[name]
            object pre = pkg != null ? RawGet(pkg, "preload") : null;
            object preFn = pre != null ? RawGet(pre, name) : null;
            if (preFn != null)
            {
                var r = Host(4, new object[] { preFn, name });
                val = r.Length > 0 ? r[0] : null;
                source = ":preload:";
            }
            else
            {
                tried.Append("\n\tno field package.preload['").Append(name).Append("']");

                // 3) Lua source file via package.path
                object pathO = pkg != null ? RawGet(pkg, "path") : null;
                if (!(pathO is string path))
                    throw new InvalidOperationException("'package.path' must be a string");
                var (file, msg) = SearchPathCore(name, path, ".", "/");
                if (file != null)
                {
                    string src = ReadAllBytesLatin1(file);
                    var l = Load(src, "@" + file);
                    if (l.Length > 0 && l[0] == null)
                        throw new InvalidOperationException(
                            "error loading module '" + name + "' from file '" + file + "':\n\t" +
                            (l.Length > 1 ? l[1] as string : null));
                    var r = Host(4, new object[] { l[0], name, file });
                    val = r.Length > 0 ? r[0] : null;
                    source = file;
                }
                else
                {
                    tried.Append(msg);

                    // 4) compiled Lua module: sibling <name>.dll with ModuleMain
                    string dll = ResolveModuleFile(name);
                    if (dll != null)
                    {
                        val = RunCompiledModule(name, dll);
                        source = dll;
                        assembly = Path.GetFileNameWithoutExtension(dll);
                    }
                    else
                    {
                        tried.Append("\n\tno file '").Append(name).Append(".dll'");
                        object cpathO = pkg != null ? RawGet(pkg, "cpath") : null;
                        var (cfile, cmsg) = SearchPathCore(name, cpathO as string ?? "", ".", "/");
                        if (cfile != null)
                            tried.Append("\n\tfile '").Append(cfile)
                                 .Append("' cannot be loaded (dynamic libraries not enabled)");
                        else
                            tried.Append(cmsg);
                        throw new InvalidOperationException("module '" + name + "' not found:" + tried);
                    }
                }
            }

            // 5) store the result (Lua 5.2 semantics): a non-nil result is recorded;
            // if the chunk itself set package.loaded[name], that value wins; else true.
            object final;
            object cur = loaded != null ? RawGet(loaded, name) : null;
            if (val != null) { if (loaded != null) RawSet(loaded, name, val); final = val; }
            else if (cur != null) final = cur;
            else { if (loaded != null) RawSet(loaded, name, true); final = true; }

            if (!modules.TryGetValue(name, out var info))
            {
                info = new ModuleInfo { Name = name, FirstLoaded = DateTime.UtcNow };
                modules[name] = info;
            }
            info.Source = source;
            info.AssemblyName = assembly;
            info.Value = final;
            info.Loaded = true;
            info.LoadCount++;
            return new object[] { final };
        }

        // load and run a transpiled module assembly's ModuleMain once
        static object RunCompiledModule(string name, string path)
        {
            Assembly asm;
            try { asm = Assembly.LoadFrom(path); }
            catch (Exception e)
            {
                throw new InvalidOperationException("error loading module '" + name + "': " + e.Message);
            }
            var t = asm.GetType("Lua.Program");
            var mi = t?.GetMethod("ModuleMain", BindingFlags.Public | BindingFlags.Static);
            if (mi == null)
                throw new InvalidOperationException("module '" + name + "' has no chunk entry");
            var res = (object[])mi.Invoke(null, new object[] { Array.Empty<object>(), new object[] { name } });
            return (res != null && res.Length > 0) ? res[0] : null;
        }

        // Build a host Lua table describing a loaded module (debug introspection),
        // or return null if the module isn't known.
        public static object ModuleInfoTable(string name)
        {
            if (!modules.TryGetValue(name, out var m)) return null;
            var t = Host(2, Empty)[0];   // newtable
            Host(1, new object[] { t, "name", m.Name });
            Host(1, new object[] { t, "loaded", m.Loaded });
            Host(1, new object[] { t, "assembly", m.AssemblyName });
            Host(1, new object[] { t, "source", m.Source });
            Host(1, new object[] { t, "builtin", m.Builtin });
            Host(1, new object[] { t, "count", (double)m.LoadCount });
            return t;
        }

        // try <name>.dll, then dotted->path: a/b/c.dll
        static string ResolveModuleFile(string name)
        {
            string baseDir = AppContext.BaseDirectory;
            string flat = Path.Combine(baseDir, name + ".dll");
            if (File.Exists(flat)) return flat;
            if (name.IndexOf('.') >= 0)
            {
                string nested = Path.Combine(baseDir, name.Replace('.', Path.DirectorySeparatorChar) + ".dll");
                if (File.Exists(nested)) return nested;
            }
            return null;
        }
    }
}
