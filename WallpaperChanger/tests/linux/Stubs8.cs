using System;
namespace System.Windows.Threading {
  public enum DispatcherPriority { Normal, Render }
  public class DispatcherTimer { public DispatcherTimer(DispatcherPriority p){} public TimeSpan Interval; public event EventHandler Tick; public void Start(){} public void Stop(){} }
  public class DispatcherUnhandledExceptionEventArgs : EventArgs { public bool Handled; public Exception Exception; }
  public delegate void DispatcherUnhandledExceptionEventHandler(object s, DispatcherUnhandledExceptionEventArgs e);
  public class Dispatcher { public event DispatcherUnhandledExceptionEventHandler UnhandledException; public static Dispatcher CurrentDispatcher { get { return new Dispatcher(); } } public static void Run(){} public object Invoke(Delegate d){ return d.DynamicInvoke(); } public object BeginInvoke(Delegate d){ return d.DynamicInvoke(); } public bool CheckAccess(){ return true; } }
}
namespace WallpaperChanger {
  public static class DesktopHost { public class Host { public IntPtr Parent, InsertAfter, Worker; } public struct POINT { public int X, Y; }
    public static Host Find(string s){ return null; } public static bool ScreenToClient(IntPtr h, ref POINT p){ return true; } public static void SinkWorker(Host h){} }
  public static class WpfTransitioner { public static string Busy; public static string BusyReason(MonitorInfo m){ return Busy; } public static void GameSettingChanged(){} }
}
