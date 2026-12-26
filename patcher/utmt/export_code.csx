// Decompiles every top-level code entry to UTMT_OUT/<name>.gml (used by dronline_patch.py), and writes
// UTMT_OUT/_object_parents.tsv (object<TAB>parent) and, only when nothing failed, UTMT_OUT/_export_complete.txt with
// the number of entries: tools/scan_camera_draw.py reads a folder later, when this output is gone.
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Collections.Generic;

EnsureDataLoaded();
string outDir = Environment.GetEnvironmentVariable("UTMT_OUT");
if (string.IsNullOrEmpty(outDir)) { ScriptError("UTMT_OUT not set"); return; }
Directory.CreateDirectory(outDir);
string completePath = Path.Combine(outDir, "_export_complete.txt");
if (File.Exists(completePath)) File.Delete(completePath);
bool parentsFailed = false;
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
// object -> parent, for the own camera's analysis of inherited Draw events (patcher/camera_scan.py). If it can't be
// written, PARENTS_FAIL says why and the patcher stops: a data.win built without it would differ from the other
// players' builds. Written to a temporary name first, so a half-written file is never taken for the whole one, and
// an empty file means that no object has a parent.
string parentsPath = Path.Combine(outDir, "_object_parents.tsv");
string parentsTmp = parentsPath + ".tmp";
try
{
    if (File.Exists(parentsPath))
        File.Delete(parentsPath);
    using (var w = new StreamWriter(parentsTmp))
    {
        foreach (var o in Data.GameObjects)
        {
            if (o != null && o.ParentId != null)
                w.WriteLine(o.Name.Content + "\t" + o.ParentId.Name.Content);
        }
    }
    File.Move(parentsTmp, parentsPath);
}
catch (Exception e)
{
    try { if (File.Exists(parentsTmp)) File.Delete(parentsTmp); } catch (Exception) { }
    parentsFailed = true;
    Console.WriteLine("PARENTS_FAIL " + e.Message.Split('\n')[0]);
}
if (failed == 0 && !parentsFailed)
{
    // the patcher goes by EXPORT_OK, so a build does not need this file
    try { File.WriteAllText(completePath, todo.Count + "\n"); }
    catch (Exception e) { Console.WriteLine("COMPLETE_FAIL " + e.Message.Split('\n')[0]); }
}
Console.WriteLine("EXPORT_OK " + todo.Count + " entries, failed " + failed);
