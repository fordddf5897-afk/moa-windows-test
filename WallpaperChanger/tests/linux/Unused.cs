// 아무도 부르지 않는 함수·값 찾기 (6.9.8). 글자 찾기가 아니라 컴파일된 프로그램에서 실제로 부르는지로 봄
// 시험 exe 를 꼭 같이 줄 것 (tests/win·tests/linux 전부): 시험이 이름으로 찾는 속성도 '시험에서 씀'으로 나옴 (6.9.8 에서 GifPlayer.OnGpu 를 지웠다가 ExplorerTest 가 떨어져 되살림)
// 쓰기: bash net48check.sh → mcs -out:Unused.exe -r:Mono.Cecil.dll Unused.cs → mono Unused.exe /tmp/net48check.exe [시험.exe ...]   (Mono.Cecil 은 /usr/lib/mono/gac 에 있음)
//  목록에 나와도 바로 지우지 말 것: 윈도우가 부르는 것(Invoke·창 함수), 이름으로 찾는 것, 시험에서 쓰는 것, 차례가 중요한 인터페이스(IDesktopWallpaper·Video.cs) 는 둠
using System; using System.Collections.Generic; using System.Linq; using Mono.Cecil; using Mono.Cecil.Cil;
static class U {
  static IEnumerable<TypeDefinition> All(IEnumerable<TypeDefinition> ts) { foreach (var t in ts) { yield return t; foreach (var n in All(t.NestedTypes)) yield return n; } }
  static string Key(MemberReference m) { var g = m as GenericInstanceMethod; if (g != null) m = g.ElementMethod; try { var mr = m as MethodReference; if (mr != null) { var d = mr.Resolve(); if (d != null) return d.FullName; } var fr = m as FieldReference; if (fr != null) { var d = fr.Resolve(); if (d != null) return d.FullName; } } catch (Exception) { } return m.FullName; }
  static bool Gen(string n) { return n.IndexOf('<') >= 0; }
  static void Main(string[] a) {
    var asm = AssemblyDefinition.ReadAssembly(a[0]); var types = All(asm.MainModule.Types).ToList();
    var refs = new Dictionary<string, HashSet<string>>();   // 불린 것 → 부른 것들
    var typeRefs = new Dictionary<string, HashSet<string>>();
    Action<string, string, Dictionary<string, HashSet<string>>> add = (to, from, d) => { HashSet<string> s; if (!d.TryGetValue(to, out s)) d[to] = s = new HashSet<string>(); s.Add(from); };
    Action<TypeReference, string> tref = null; tref = (t, from) => { if (t == null) return; var gi = t as GenericInstanceType; if (gi != null) foreach (var x in gi.GenericArguments) tref(x, from); var el = t.GetElementType(); if (el != null) add(el.FullName, from, typeRefs); };
    Action<MethodDefinition, string> scan = (m, who) => {
      tref(m.ReturnType, who); foreach (var p in m.Parameters) tref(p.ParameterType, who);
      if (!m.HasBody) return; foreach (var v in m.Body.Variables) tref(v.VariableType, who);
      foreach (var i in m.Body.Instructions) { var mr = i.Operand as MethodReference; if (mr != null) { add(Key(mr), who, refs); tref(mr.DeclaringType, who); var gm = mr as GenericInstanceMethod; if (gm != null) foreach (var x in gm.GenericArguments) tref(x, who); }
        var fr = i.Operand as FieldReference; if (fr != null) { add((i.OpCode == OpCodes.Stfld || i.OpCode == OpCodes.Stsfld ? "W " : "") + Key(fr), who, refs); tref(fr.DeclaringType, who); }
        var tr = i.Operand as TypeReference; if (tr != null) tref(tr, who); } };
    foreach (var t in types) foreach (var m in t.Methods) scan(m, m.FullName);
    var testRefs = new HashSet<string>();
    foreach (var f in a.Skip(1)) { var ta = AssemblyDefinition.ReadAssembly(f); foreach (var t in All(ta.MainModule.Types)) foreach (var m in t.Methods) if (m.HasBody) foreach (var i in m.Body.Instructions) { var mm = i.Operand as MemberReference; if (mm != null) testRefs.Add(mm.FullName); var s = i.Operand as string; if (s != null) testRefs.Add("S " + s); } }
    var dead = new HashSet<string>(); bool more = true; int round = 0;
    while (more) { more = false; round++;
      foreach (var t in types) { if (Gen(t.Name)) continue;
        foreach (var m in t.Methods) {
          if (dead.Contains(m.FullName) || Gen(m.Name) || m.IsConstructor || m == asm.EntryPoint) continue;
          if (m.IsVirtual && !m.IsNewSlot) continue;   // override
          if (t.IsInterface || m.HasOverrides) continue;
          if (m.IsVirtual && t.HasInterfaces) continue;   // 인터페이스 구현일 수 있음
          HashSet<string> s; bool used = refs.TryGetValue(m.FullName, out s) && s.Any(x => x != m.FullName && !dead.Contains(x) && !DeadGen(x, dead));
          if (!used) { dead.Add(m.FullName); more = true; Console.WriteLine(round + "\t함수\t" + t.FullName.Replace("WallpaperChanger.", "") + "\t" + m.Name + "(" + m.Parameters.Count + ")" + (m.IsPInvokeImpl ? " [윈도우 함수]" : "") + (testRefs.Any(x => x == m.FullName) || testRefs.Contains("S " + m.Name) || (m.IsGetter || m.IsSetter) && testRefs.Contains("S " + m.Name.Substring(4)) ? "\t시험에서 씀" : "")); } }
        foreach (var f in t.Fields) { if (dead.Contains(f.FullName) || Gen(f.Name) || f.IsLiteral || t.IsEnum) continue; if (t.IsValueType && !t.IsAbstract) { continue; }
          HashSet<string> s; bool read = refs.TryGetValue(f.FullName, out s) && s.Any(x => !dead.Contains(x));
          if (!read) { dead.Add(f.FullName); more = true; HashSet<string> w; bool wr = refs.TryGetValue("W " + f.FullName, out w); Console.WriteLine(round + "\t" + (wr ? "넣기만 하는 값" : "값") + "\t" + t.FullName.Replace("WallpaperChanger.", "") + "\t" + f.Name + (testRefs.Contains(f.FullName) || testRefs.Contains("S " + f.Name) ? "\t시험에서 씀" : "")); } } } }
    foreach (var t in types) { if (Gen(t.Name) || t.Name == "Program") continue; HashSet<string> s; bool used = typeRefs.TryGetValue(t.FullName, out s) && s.Any(x => x.IndexOf(t.FullName + "::") < 0); if (!used) { bool consts = t.Fields.Count > 0 && t.Fields.All(f => f.IsLiteral || f.Name == "value__"); Console.WriteLine("-\t형식\t" + t.FullName.Replace("WallpaperChanger.", "") + "\t" + (consts ? "(상수·묶음만)" : "")); } }
    foreach (var t in types) foreach (var f in t.Fields) if (f.IsLiteral && !t.IsEnum) Console.WriteLine("-\t상수\t" + t.FullName.Replace("WallpaperChanger.", "") + "\t" + f.Name);
  }
  static bool DeadGen(string caller, HashSet<string> dead) { return false; }
}
