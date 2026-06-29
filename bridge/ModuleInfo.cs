using System;
using System.Collections.Generic;

namespace LuaBridge
{
    // Metadata about a loaded Lua module. Kept deliberately open so future
    // features (versioning, source tracking, hot-reload, dependency graphs,
    // debug inspection) can attach here without touching require()'s callers.
    public sealed class ModuleInfo
    {
        public string Name;            // the name passed to require()
        public object Value;           // the module's return value (cached)
        public string AssemblyName;    // assembly the chunk came from
        public string Source;          // resolved file path, if known
        public bool Loaded;            // chunk has finished running
        public bool Builtin;           // a standard library, not a compiled .dll
        public int LoadCount;          // times require resolved this module
        public DateTime FirstLoaded;   // when it was first run
        public readonly Dictionary<string, object> Extra = new Dictionary<string, object>();

        public override string ToString() =>
            $"module '{Name}' [{(Builtin ? "builtin" : AssemblyName)}] loaded={Loaded} x{LoadCount}";
    }
}
