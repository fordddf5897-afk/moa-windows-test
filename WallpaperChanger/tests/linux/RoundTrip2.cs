// 설정 창을 열고 아무것도 안 바꾸고 저장 → 저장된 값 (탭 합치기 전후 같아야 함)
using System; using System.Collections.Generic; using System.Drawing; using System.IO; using System.Text; using System.Windows.Forms; using WallpaperChanger;
static class RT {
  [STAThread] static int Main(string[] a) {
    Console.OutputEncoding = new UTF8Encoding(false);
    AppInfo.Dir = Path.GetFullPath(a[0]); Directory.CreateDirectory(AppInfo.Dir);
    Application.EnableVisualStyles(); Theme.Init();
    AppConfig cfg = new AppConfig(); cfg.SameForAll = false; cfg.IntervalSeconds = 90; cfg.Flow = "Left"; cfg.AlignToClock = false;
    cfg.UseBangju = false; cfg.UseGpu = true; cfg.UseGpuVideo = false; cfg.GameOneMonitor = true; cfg.ResumeOnStart = true; cfg.AutoStart = true; cfg.ResumeHold = false; cfg.AlignToClock = true;
    string[] tr = { "Random", "Fade", "None" }; string[] dir = { "Random", "Left", "Auto" }; string[] tf = { "Cascade", "Together", "Whole" };
    for (int i = 0; i < 3; i++) {
      MonitorSetting m = MonitorSetting.CreateDefault(); m.Id = "M" + i; m.Index = i + 1; m.Name = (i + 1) + "번";
      m.Width = i == 2 ? 1440 : 2560; m.Height = i == 2 ? 2560 : 1440; m.X = i * 3000;
      m.Folder = "/tmp/rt-pics-" + i; m.Source = i == 1 ? "Url" : "Folder"; m.Url = i == 1 ? "http://nas/x" : "";
      m.Order = i == 0 ? "Sequential" : "Random"; m.Fit = i == 2 ? "Fit" : "Crop"; m.Focus = i == 0 ? "Top" : "0.3,0.7";
      m.Orientation = i == 1 ? "Portrait" : "Auto"; m.Background = i == 2 ? "#112233" : "Blur"; m.Layout = new[] { "Single", "Mix", "Always" }[i];
      m.TileCount = i == 2 ? 3 : 0; m.TileGap = 4 + i; m.Transition = tr[i]; m.Direction = dir[i]; m.Playlist = i == 0 ? "Fade,Slide" : "";
      m.PlaylistOrder = i == 0 ? "Sequential" : "Shuffle"; m.AnimateGif = i != 1; m.VideoSound = i == 0; m.TileFx = tf[i]; m.TransitionMs = 700 + i * 300;
      if (i == 1) m.OwnInterval = 120;
      cfg.Monitors.Add(m);
    }
    AppConfig saved = null;
    using (SettingsForm f = new SettingsForm(cfg)) {
      f.SaveHandler = delegate (AppConfig c) { saved = c; };
      f.Show(); Application.DoEvents();
      for (int i = 0; i < 3; i++) { f.SelectMonitor(i); Application.DoEvents(); }   // 모니터마다 한 번씩 골라 칸 → 값을 다시 읽게
      ((Button)f.AcceptButton).PerformClick(); Application.DoEvents();
      List<string> names = new List<string>(); Names(f, names); names.Sort();
      File.WriteAllText(Path.Combine(AppInfo.Dir, "controls.txt"), string.Join("\n", names.ToArray()));
      f.Close();
    }
    StringBuilder sb = new StringBuilder();
    sb.AppendLine("Interval=" + saved.IntervalSeconds + " Same=" + saved.SameForAll + " Flow=" + saved.Flow + " Align=" + saved.AlignToClock + " Bangju=" + saved.UseBangju +
                  " Gpu=" + saved.UseGpu + " GpuVideo=" + saved.UseGpuVideo + " Game=" + saved.GameOneMonitor + " Resume=" + saved.ResumeOnStart + " Auto=" + saved.AutoStart + " Hold=" + saved.ResumeHold);
    foreach (MonitorSetting m in saved.Monitors) { IniSection s = new IniSection(); m.ToIni(s, true); sb.AppendLine("[" + m.Id + "]"); foreach (var kv in s.Values) sb.AppendLine(kv.Key + "=" + kv.Value); }
    File.WriteAllText(Path.Combine(AppInfo.Dir, "saved.txt"), sb.ToString());
    Console.WriteLine("저장 값 " + sb.Length + "자");
    return 0;
  }
  static void Names(Control c, List<string> l) { foreach (Control x in c.Controls) { if (x.Name.Length > 0) l.Add(x.Name + " " + x.GetType().Name); Names(x, l); } }
}
