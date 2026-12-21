# Read-only access check. Test handle acquisition, never create or change objects.
$ErrorActionPreference = 'Stop'
if (-not ('LectureDirectoryAccess' -as [type])) {
    Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;
public static class LectureDirectoryAccess {
    [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern SafeFileHandle CreateFileW(string path, uint access, uint share,
        IntPtr security, uint mode, uint flags, IntPtr template);
    public static string Probe(string path, uint access) {
        using (var h = CreateFileW(path, access, 7, IntPtr.Zero, 3, 0x02200000, IntPtr.Zero)) {
            if (!h.IsInvalid) return "yes";
            return Marshal.GetLastWin32Error() == 5 ? "no" : "unknown";
        }
    }
}
"@
}
$root = Split-Path -Parent $PSScriptRoot
$areas = [ordered]@{project='.';app='app';data='data';lectures='data/lectures';derived='data/lecture_out';index='index';current='index/lecture-v2';runtime='../runtime';python='../runtime/python_env'}
foreach ($entry in $areas.GetEnumerator()) {
    $path = [IO.Path]::GetFullPath((Join-Path $root $entry.Value))
    $row = [ordered]@{Area=$entry.Key;List='?';AddFile='?';AddDir='?';DeleteChild='?';ChangeACL='?';BroadACE='?'}
    try {
        $cursor = [IO.DirectoryInfo]::new($path)
        while ($null -ne $cursor) {
            if (!$cursor.Exists -or ($cursor.Attributes -band [IO.FileAttributes]::ReparsePoint)) {throw 'Unavailable'}
            $cursor = $cursor.Parent
        }
        $acl = Get-Acl -LiteralPath $path
        $entries = foreach ($rule in $acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])) {
            $group = switch ($rule.IdentityReference.Value) {
                'S-1-1-0' {'Everyone'}
                'S-1-5-11' {'Authenticated'}
                'S-1-5-32-545' {'Users'}
            }
            if ($group) {
                $origin = if ($rule.IsInherited) {'inherited'} else {'direct'}
                "$group/$origin/$($rule.AccessControlType)/$([int]$rule.FileSystemRights)/$($rule.PropagationFlags)"
            }
        }
        $row.BroadACE = $entries -join ';'
        foreach ($item in @{List=1;AddFile=2;AddDir=4;DeleteChild=64;ChangeACL=262144}.GetEnumerator()) {
            $row[$item.Key] = [LectureDirectoryAccess]::Probe($path, $item.Value)
        }
    } catch { $row.BroadACE='unavailable' }
    [pscustomobject]$row
}
