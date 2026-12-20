param(
    [Parameter(Mandatory=$true)][long]$Hwnd,
    [Parameter(Mandatory=$true)][string]$Path
)
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class DropMsg {
  [DllImport("user32.dll", SetLastError=true)] public static extern bool PostMessage(IntPtr hWnd, uint Msg, IntPtr wParam, IntPtr lParam);
  [DllImport("kernel32.dll", SetLastError=true)] public static extern IntPtr GlobalAlloc(uint uFlags, UIntPtr dwBytes);
  [DllImport("kernel32.dll", SetLastError=true)] public static extern IntPtr GlobalLock(IntPtr hMem);
  [DllImport("kernel32.dll", SetLastError=true)] public static extern bool GlobalUnlock(IntPtr hMem);
  [DllImport("kernel32.dll", SetLastError=true)] public static extern IntPtr GlobalFree(IntPtr hMem);
  public static bool Drop(IntPtr hWnd, string path) {
    byte[] text = System.Text.Encoding.Unicode.GetBytes(path + "\0\0");
    int size = 20 + text.Length;
    IntPtr mem = GlobalAlloc(0x0042, (UIntPtr)size); // GHND
    if (mem == IntPtr.Zero) return false;
    IntPtr p = GlobalLock(mem);
    byte[] data = new byte[size];
    BitConverter.GetBytes(20).CopyTo(data, 0);      // DROPFILES.pFiles
    BitConverter.GetBytes(0).CopyTo(data, 4);       // pt.x
    BitConverter.GetBytes(0).CopyTo(data, 8);       // pt.y
    BitConverter.GetBytes(0).CopyTo(data, 12);      // fNC
    BitConverter.GetBytes(1).CopyTo(data, 16);      // fWide
    text.CopyTo(data, 20);
    Marshal.Copy(data, 0, p, size);
    GlobalUnlock(mem);
    // WM_DROPFILES
    return PostMessage(hWnd, 0x0233, mem, IntPtr.Zero);
  }
}
'@
$hwndPtr=[IntPtr]$Hwnd
$ok=[DropMsg]::Drop($hwndPtr, $Path)
Write-Output "drop=$ok hwnd=$Hwnd path=$Path"
