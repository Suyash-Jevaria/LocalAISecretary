# Creates the "Secretary" shortcuts (desktop + Start menu) that start the Secretary Windows app.
# Run once after cloning:  powershell -ExecutionPolicy Bypass -File tools\install_shortcuts.ps1
# The shortcuts carry the app ID LocalSecretary.App, so the running app and a taskbar pin share one button.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = (& py -3 -c "import sys; print(sys.executable)").Trim()
$pythonw = Join-Path (Split-Path $python) 'pythonw.exe'
if (-not (Test-Path $pythonw)) { throw "pythonw.exe not found next to $python. Install Python 3 from python.org." }

Add-Type -TypeDefinition @'
using System; using System.Runtime.InteropServices;
[ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IPropertyStore { int GetCount(out uint c); int GetAt(uint i, out PropKey k); int GetValue(ref PropKey k, out PropVariant v);
  int SetValue(ref PropKey k, ref PropVariant v); int Commit(); }
[StructLayout(LayoutKind.Sequential, Pack = 4)] public struct PropKey { public Guid fmtid; public uint pid; }
[StructLayout(LayoutKind.Sequential)] public struct PropVariant { public ushort vt; ushort r1, r2, r3; public IntPtr p; int pad; }
[ComImport, Guid("0000010b-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IPersistFile { void GetClassID(out Guid g); [PreserveSig] int IsDirty(); void Load([MarshalAs(UnmanagedType.LPWStr)] string f, uint m);
  void Save([MarshalAs(UnmanagedType.LPWStr)] string f, bool remember); void SaveCompleted(string f); void GetCurFile(out IntPtr f); }
[ComImport, Guid("00021401-0000-0000-C000-000000000046")] class ShellLink { }
public static class AppId {
  public static void Set(string lnk, string id) {
    var link = new ShellLink(); var pf = (IPersistFile)link; pf.Load(lnk, 2);
    var store = (IPropertyStore)link;
    var key = new PropKey { fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), pid = 5 };
    var v = new PropVariant { vt = 31, p = Marshal.StringToCoTaskMemUni(id) };
    store.SetValue(ref key, ref v); store.Commit(); pf.Save(lnk, true); Marshal.FreeCoTaskMem(v.p);
  }
}
'@

$sh = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath('Desktop'), (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'))) {
  $path = Join-Path $dir 'Secretary.lnk'
  $l = $sh.CreateShortcut($path)
  $l.TargetPath = $pythonw
  $l.Arguments = '-I "' + (Join-Path $root 'tools\secretary_app.pyw') + '"'
  $l.WorkingDirectory = $root
  $l.IconLocation = (Join-Path $root 'tools\secretary.ico') + ',0'
  $l.Description = 'Local Secretary'
  $l.Save()
  [AppId]::Set($path, 'LocalSecretary.App')
  Write-Output "Created $path"
}
Write-Output 'Done. To pin it: Start -> type Secretary -> right-click -> Pin to taskbar.'
