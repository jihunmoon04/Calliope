# Creates "Calliope" shortcuts on the Desktop and in the Start menu (UI-5). They run
# start-calliope.cmd minimized: the server's console stays in the taskbar and the app opens in its
# own window. Run by install-calliope-shortcut.cmd at the repository root.
$ErrorActionPreference = "Stop"
$root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$target = Join-Path $root "start-calliope.cmd"
$icon = Join-Path $root "viewer\icons\calliope.ico"
$shell = New-Object -ComObject WScript.Shell
$places = @(
    [Environment]::GetFolderPath("Desktop"),
    (Join-Path ([Environment]::GetFolderPath("StartMenu")) "Programs")
)
foreach ($place in $places) {
    $path = Join-Path $place "Calliope.lnk"
    $link = $shell.CreateShortcut($path)
    $link.TargetPath = $target
    $link.WorkingDirectory = "$root"
    $link.WindowStyle = 7
    $link.IconLocation = "$icon,0"
    $link.Description = "Calliope - AI chess commentary"
    $link.Save()
    Write-Host "Created $path"
}
