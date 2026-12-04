// Decompiles every top-level code entry to UTMT_OUT/<name>.gml (used by dronline_patch.py), and writes
// UTMT_OUT/_object_parents.tsv (object<TAB>parent).
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Collections.Generic;

EnsureDataLoaded();
string outDir = Environment.GetEnvironmentVariable("UTMT_OUT");
if (string.IsNullOrEmpty(outDir)) { ScriptError("UTMT_OUT not set"); return; }
Directory.CreateDirectory(outDir);
GlobalDecompileContext ctx = new(Data);
var settings = Data.ToolInfo.DecompilerSettings;
List<UndertaleCode> todo = Data.Code.Where(c => c != null && c.ParentEntry is null).ToList();
int failed = 0;
await Task.Run(() => Parallel.ForEach(todo, code =>
{
    try
    {
        string text = new Underanalyzer.Decompiler.DecompileContext(ctx, code, settings).DecompileToString();
        File.WriteAllText(Path.Combine(outDir, code.Name.Content + ".gml"), text);
    }
    catch (Exception e)
    {
        System.Threading.Interlocked.Increment(ref failed);
        Console.WriteLine("DECOMPILE_FAIL " + code.Name.Content + ": " + e.Message.Split('\n')[0]);
    }
}));
// object -> parent, for the own camera's analysis of inherited Draw events (patcher/camera_scan.py)
using (var w = new StreamWriter(Path.Combine(outDir, "_object_parents.tsv")))
{
    foreach (var o in Data.GameObjects)
    {
        if (o != null && o.ParentId != null)
            w.WriteLine(o.Name.Content + "\t" + o.ParentId.Name.Content);
    }
}
Console.WriteLine("EXPORT_OK " + todo.Count + " entries, failed " + failed);
