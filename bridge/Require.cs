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

        public static object[] Require(string name)
        {
            if (modules.TryGetValue(name, out var existing) && existing.Loaded)
            {
                existing.LoadCount++;
                return new object[] { existing.Value };
            }

            string path = ResolveModuleFile(name);
            if (path == null)
                throw new InvalidOperationException(
                    "module '" + name + "' not found (no compiled '" + name + ".dll')");

            var info = new ModuleInfo
            {
                Name = name,
                Source = path,
                AssemblyName = Path.GetFileNameWithoutExtension(path),
                FirstLoaded = DateTime.UtcNow,
                LoadCount = 1,
            };
            modules[name] = info;   // register before running (allows self-reference)

            Assembly asm;
            try { asm = Assembly.LoadFrom(path); }
            catch (Exception e)
            {
                modules.Remove(name);
                throw new InvalidOperationException("error loading module '" + name + "': " + e.Message);
            }

            var t = asm.GetType("Lua.Program");
            var mi = t?.GetMethod("ModuleMain", BindingFlags.Public | BindingFlags.Static);
            if (mi == null)
            {
                modules.Remove(name);
                throw new InvalidOperationException("module '" + name + "' has no chunk entry");
            }

            var res = (object[])mi.Invoke(null, new object[] { Array.Empty<object>(), new object[] { name } });
            object mod = (res != null && res.Length > 0 && res[0] != null) ? res[0] : (object)true;
            info.Value = mod;
            info.Loaded = true;
            return new object[] { mod };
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
