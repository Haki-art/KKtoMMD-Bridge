param(
    [Parameter(Mandatory=$true)][string]$Model,
    [Parameter(Mandatory=$true)][string]$Vmd,
    [Parameter(Mandatory=$true)][string]$OutDir,
    [switch]$HideBones,
    [int]$ZoomOut = 0,
    [int]$Frame = 0
)
$ErrorActionPreference='Stop'
Add-Type @'
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public static class MMDAuto {
  public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
  [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc cb, IntPtr l);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder sb, int n);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetClassName(IntPtr h, StringBuilder sb, int n);
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint msg, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
  [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint flags, uint dx, uint dy, int data, UIntPtr extra);
  [DllImport("kernel32.dll", SetLastError=true)] public static extern IntPtr GlobalAlloc(uint flags, UIntPtr bytes);
  [DllImport("kernel32.dll", SetLastError=true)] public static extern IntPtr GlobalLock(IntPtr mem);
  [DllImport("kernel32.dll", SetLastError=true)] public static extern bool GlobalUnlock(IntPtr mem);

  public static List<string> List(int pid) {
    var list = new List<string>();
    EnumWindows(delegate(IntPtr h, IntPtr l) {
      uint p; GetWindowThreadProcessId(h, out p);
      if (p == (uint)pid) {
        var sb = new StringBuilder(512); GetWindowText(h, sb, 512);
        list.Add(h.ToInt64() + "|" + IsWindowVisible(h) + "|" + sb.ToString());
      }
      return true;
    }, IntPtr.Zero);
    return list;
  }
  public static IntPtr Find(int pid, string titlePart) {
    IntPtr found = IntPtr.Zero;
    EnumWindows(delegate(IntPtr h, IntPtr l) {
      uint p; GetWindowThreadProcessId(h, out p);
      if (p == (uint)pid) {
        var sb = new StringBuilder(512); GetWindowText(h, sb, 512);
        if (sb.ToString().IndexOf(titlePart, StringComparison.OrdinalIgnoreCase) >= 0) {
          found = h; return false;
        }
      }
      return true;
    }, IntPtr.Zero);
    return found;
  }
  public static IntPtr FindDialog(int pid, IntPtr main) {
    IntPtr found = IntPtr.Zero;
    EnumWindows(delegate(IntPtr h, IntPtr l) {
      uint p; GetWindowThreadProcessId(h, out p);
      if (p == (uint)pid && h != main && IsWindowVisible(h)) {
        var sb = new StringBuilder(256); GetClassName(h, sb, 256);
        if (sb.ToString() == "#32770") { found = h; return false; }
      }
      return true;
    }, IntPtr.Zero);
    return found;
  }
  public static void Ok(IntPtr h) { PostMessage(h, 0x0111, (IntPtr)1, IntPtr.Zero); }
  public static void Move(IntPtr h) { SetWindowPos(h, IntPtr.Zero, 0, 0, 1727, 914, 0x0004); }
  public static void Front(IntPtr h) {
    ShowWindow(h, 5);
    SetWindowPos(h, new IntPtr(-1), 0, 0, 1727, 914, 0x0040);
    BringWindowToTop(h);
    SetForegroundWindow(h);
  }
  public static void Zoom(int notches) {
    SetCursorPos(1150, 450);
    for (int i = 0; i < notches; i++) mouse_event(0x0800, 0, 0, -120, UIntPtr.Zero);
  }
  public static void Click(int x, int y) {
    SetCursorPos(x, y);
    mouse_event(0x0002, 0, 0, 0, UIntPtr.Zero);
    mouse_event(0x0004, 0, 0, 0, UIntPtr.Zero);
  }
  public static bool Drop(IntPtr hWnd, string path) {
    byte[] text = Encoding.Unicode.GetBytes(path + "\0\0");
    int size = 20 + text.Length;
    IntPtr mem = GlobalAlloc(0x0042, (UIntPtr)size);
    if (mem == IntPtr.Zero) return false;
    IntPtr p = GlobalLock(mem);
    byte[] data = new byte[size];
    BitConverter.GetBytes(20).CopyTo(data, 0);
    BitConverter.GetBytes(0).CopyTo(data, 4);
    BitConverter.GetBytes(0).CopyTo(data, 8);
    BitConverter.GetBytes(0).CopyTo(data, 12);
    BitConverter.GetBytes(1).CopyTo(data, 16);
    text.CopyTo(data, 20);
    Marshal.Copy(data, 0, p, size);
    GlobalUnlock(mem);
    return PostMessage(hWnd, 0x0233, mem, IntPtr.Zero);
  }
}
'@
Add-Type -AssemblyName System.Drawing
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
function Save-Screen([string]$name) {
  $bmp=New-Object System.Drawing.Bitmap 1727,914
  $g=[System.Drawing.Graphics]::FromImage($bmp)
  $g.CopyFromScreen(0,0,0,0,$bmp.Size)
  $bmp.Save((Join-Path $OutDir $name),[System.Drawing.Imaging.ImageFormat]::Png)
  $g.Dispose(); $bmp.Dispose()
}
$exe='D:\motion bake\MikuMikuDance_CHS.exe'
$p=Start-Process -FilePath $exe -ArgumentList ('"'+$Model+'"') -WorkingDirectory 'D:\motion bake' -PassThru
Start-Sleep -Seconds 8
Write-Output ("PID "+$p.Id)
[MMDAuto]::List($p.Id) | ForEach-Object { Write-Output $_ }
$main=[MMDAuto]::Find($p.Id,'MikuMikuDance')
$info=[MMDAuto]::FindDialog($p.Id,$main)
Write-Output ("info="+$info+" main="+$main)
if ($info -ne [IntPtr]::Zero) { [MMDAuto]::Ok($info); Start-Sleep -Seconds 2 }
[MMDAuto]::Front($main) | Out-Null
Start-Sleep -Milliseconds 800
$drop=[MMDAuto]::Drop($main,$Vmd)
Write-Output ("drop="+$drop)
Start-Sleep -Seconds 2
$confirm=[MMDAuto]::FindDialog($p.Id,$main)
Write-Output ("confirm="+$confirm)
Save-Screen 'mmd_confirmation.png'
if ($confirm -ne [IntPtr]::Zero) { [MMDAuto]::Ok($confirm); Start-Sleep -Seconds 4 }
if ($Frame -gt 0) {
    Add-Type -AssemblyName System.Windows.Forms
    [MMDAuto]::Front($main) | Out-Null
    Start-Sleep -Milliseconds 500
    [MMDAuto]::Click(205, 129)
    Start-Sleep -Milliseconds 500
    [System.Windows.Forms.SendKeys]::SendWait('^a')
    [System.Windows.Forms.SendKeys]::SendWait([string]$Frame)
    [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
    Start-Sleep -Seconds 1
}
if ($ZoomOut -gt 0) {
    [MMDAuto]::Front($main) | Out-Null
    Start-Sleep -Milliseconds 500
    [MMDAuto]::Zoom($ZoomOut)
    Start-Sleep -Milliseconds 800
}
if ($HideBones) {
    Add-Type -AssemblyName System.Windows.Forms
    [MMDAuto]::Front($main) | Out-Null
    Start-Sleep -Milliseconds 500
    [System.Windows.Forms.SendKeys]::SendWait('c')
    Start-Sleep -Milliseconds 800
    [MMDAuto]::Front($main) | Out-Null
    Save-Screen 'mmd_hidden.png'
}
Save-Screen 'mmd_loaded.png'
Write-Output ("screens="+$OutDir)
