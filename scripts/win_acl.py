import os
import subprocess
from pathlib import Path

CHECK = r"""
$ErrorActionPreference = 'Stop'
$file = $env:EK_PRIVATE_FILE
$sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User
if ($env:EK_SET_ACL -eq '1') {
    $acl = [System.Security.AccessControl.FileSecurity]::new()
    $acl.SetAccessRuleProtection($true, $false)
    $acl.AddAccessRule([System.Security.AccessControl.FileSystemAccessRule]::new($sid, 'FullControl', 'Allow'))
    [System.IO.File]::SetAccessControl($file, $acl)
}
$acl = [System.IO.File]::GetAccessControl($file)
$allowed = @($sid.Value, 'S-1-5-18', 'S-1-5-32-544')
if ($acl.GetOwner([System.Security.Principal.SecurityIdentifier]).Value -notin $allowed) { exit 1 }
$mine = $false
foreach ($rule in $acl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier])) {
    if ($rule.AccessControlType -ne 'Allow') { continue }
    if ($rule.IdentityReference.Value -notin $allowed) { exit 1 }
    if ($rule.IdentityReference.Value -eq $sid.Value) { $mine = $true }
}
if (-not $mine) { exit 1 }
exit 0
"""


def is_private(path, *, protect=False):
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command", CHECK],
                            env={**os.environ, "EK_PRIVATE_FILE": str(path), "EK_SET_ACL": str(int(protect))},
                            stdin=subprocess.DEVNULL, capture_output=True)
    return result.returncode == 0


def restrict(path):
    if not is_private(path, protect=True):
        raise ValueError("无法设置并核实 Windows 私密文件权限，未写入凭据")
