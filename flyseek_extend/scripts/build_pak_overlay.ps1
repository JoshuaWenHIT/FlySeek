[CmdletBinding()]
param(
    [string]$ProjectRoot  = "F:\UE4\FlySeek",
    [string]$PakName      = "flyseek_humans_001_P",
    [string]$UERoot       = "",
    [string]$MountPrefix  = "../../../AirVLN/Content/FlySeek"
)

$ErrorActionPreference = "Stop"
function Step($msg) { Write-Host ""; Write-Host "==> $msg" -ForegroundColor Cyan }
function OK($msg)   { Write-Host "    [OK]  $msg" -ForegroundColor Green }
function Warn($msg) { Write-Host "    [WARN] $msg" -ForegroundColor Yellow }
function Fail($msg) { Write-Host "    [FAIL] $msg" -ForegroundColor Red; exit 1 }

Step "1/6  Locate UnrealPak.exe"

if (-not $UERoot) {
    $candidates = @(
        "F:\Epic\UE_4.27\Engine\Binaries\Win64\UnrealPak.exe",
        "F:\Program Files\Epic Games\UE_4.27\Engine\Binaries\Win64\UnrealPak.exe",
        "D:\Epic\UE_4.27\Engine\Binaries\Win64\UnrealPak.exe",
        "C:\Program Files\Epic Games\UE_4.27\Engine\Binaries\Win64\UnrealPak.exe",
        "D:\Program Files\Epic Games\UE_4.27\Engine\Binaries\Win64\UnrealPak.exe",
        "E:\Epic\UE_4.27\Engine\Binaries\Win64\UnrealPak.exe"
    )
    foreach ($p in $candidates) {
        if (Test-Path $p) { $UnrealPak = $p; break }
    }
    if (-not $UnrealPak) {
        $drives = @("C:\","D:\","E:\","F:\") | Where-Object { Test-Path $_ }
        $hit = Get-ChildItem -Path $drives -Recurse -Filter "UnrealPak.exe" -ErrorAction SilentlyContinue |
               Where-Object { $_.FullName -match "UE_4\.27" } |
               Select-Object -First 1
        if ($hit) { $UnrealPak = $hit.FullName }
    }
} else {
    $UnrealPak = Join-Path $UERoot "Engine\Binaries\Win64\UnrealPak.exe"
}

if (-not (Test-Path $UnrealPak)) {
    Fail "UnrealPak.exe not found. Pass -UERoot 'F:\path\to\UE_4.27' to specify."
}
OK "UnrealPak.exe: $UnrealPak"

Step "2/6  Check Cooked directory (must be LinuxNoEditor) and locate AssetRegistry.bin"

$projectName  = Split-Path $ProjectRoot -Leaf
$cookedRoot   = Join-Path $ProjectRoot "Saved\Cooked\LinuxNoEditor"
$projectCookedDir = Join-Path $cookedRoot "$projectName"
$cookedDir    = Join-Path $projectCookedDir "Content\FlySeek"
$assetRegBin  = Join-Path $projectCookedDir "AssetRegistry.bin"
OK "Project name (auto-detected): $projectName"
OK "Expected cooked subdir: $cookedDir"
OK "Expected AssetRegistry.bin: $assetRegBin"

if (-not (Test-Path $cookedRoot)) {
    Fail "Cooked directory not found: $cookedRoot`nGo back to UE: File -> Cook Content for Linux"
}
if (-not (Test-Path $cookedDir)) {
    Fail "FlySeek subdir not found: $cookedDir`nPossible causes:`n  a) /Game/FlySeek not added to Project Settings -> Packaging -> Additional Asset Directories to Cook`n  b) Project name is not '$projectName'. Pass -ProjectRoot with the correct path."
}
if (-not (Test-Path $assetRegBin)) {
    Fail "AssetRegistry.bin not found: $assetRegBin`nThis file is required for simListAssets() on Linux to see FlySeek assets.`nIf File -> Cook Content for Linux did not produce it, try Project Settings -> Packaging and enable 'Generate Chunks' / 'Use Pak File', then re-cook."
}

$cookedFiles = Get-ChildItem $cookedDir -Recurse -File |
               Where-Object { $_.Extension -in ".uasset",".uexp",".ubulk" }
OK "Found $($cookedFiles.Count) cooked files (.uasset/.uexp/.ubulk)"

if ($cookedFiles.Count -lt 10) {
    Warn "Fewer than 10 cooked files found. Cook may have failed. Continuing, but watch the final pak size."
}

Step "3/6  Generate PakList.txt (each line: ""<src>"" ""<pak-internal target>"")"

$pakListPath = Join-Path $ProjectRoot "PakList.txt"
$pakOutPath  = Join-Path $ProjectRoot "$PakName.pak"

$assetRegistryMount = $MountPrefix -replace '/Content/FlySeek$', ''

$lines = New-Object System.Collections.Generic.List[string]

$lines.Add(('"{0}" "{1}/AssetRegistry.bin"' -f $assetRegBin, $assetRegistryMount))
OK "Added AssetRegistry.bin -> $assetRegistryMount/AssetRegistry.bin"

foreach ($f in $cookedFiles) {
    $rel = $f.FullName.Substring($cookedDir.Length + 1).Replace("\","/")
    $dst = "$MountPrefix/$rel"
    $lines.Add(('"{0}" "{1}"' -f $f.FullName, $dst))
}

$utf8NoBom = New-Object System.Text.UTF8Encoding $false
[System.IO.File]::WriteAllLines($pakListPath, $lines, $utf8NoBom)
OK "Wrote $($lines.Count) lines to $pakListPath (1 AssetRegistry + $($cookedFiles.Count) asset files)"

Write-Host "    [first 4 lines preview]" -ForegroundColor Gray
Get-Content $pakListPath -TotalCount 4 | ForEach-Object { Write-Host "      $_" -ForegroundColor Gray }

$firstLine = (Get-Content $pakListPath -TotalCount 1)
if ($firstLine -notmatch '"[A-Z]:\\.*AssetRegistry\.bin" "\.\./\.\./\.\./AirVLN/AssetRegistry\.bin"') {
    Fail "PakList.txt first line should be AssetRegistry.bin entry. Got: $firstLine`nExpected form: ""F:\...\AssetRegistry.bin"" ""../../../AirVLN/AssetRegistry.bin"""
}
OK "PakList.txt first line is AssetRegistry.bin (correct)"

$secondLine = (Get-Content $pakListPath -TotalCount 2)[-1]
if ($secondLine -notmatch '"[A-Z]:\\.*\.uasset" "\.\./\.\./\.\./AirVLN/Content/FlySeek/.*\.uasset"') {
    Fail "PakList.txt second line format wrong! Got: $secondLine`nExpected form: ""F:\...\Walking.uasset"" ""../../../AirVLN/Content/FlySeek/Animations/Walking.uasset"""
}
OK "PakList.txt asset-line format validation passed"

Step "4/6  Invoke UnrealPak.exe to build .pak"

if (Test-Path $pakOutPath) {
    Remove-Item $pakOutPath -Force
    Warn "Deleted existing old pak"
}

& "$UnrealPak" "$pakOutPath" "-Create=$pakListPath" -compress -compressionformats=Zlib
if ($LASTEXITCODE -ne 0) {
    Fail "UnrealPak.exe exited with code $LASTEXITCODE"
}
if (-not (Test-Path $pakOutPath)) {
    Fail "UnrealPak.exe finished but no pak produced: $pakOutPath"
}
$pakSize = (Get-Item $pakOutPath).Length / 1MB
OK ("Pak built successfully: {0}  ({1:N1} MB)" -f $pakOutPath, $pakSize)

if ($pakSize -lt 5) {
    Warn "Pak file <5MB, content may be missing. Watch the -List output below."
}
if ($pakSize -gt 500) {
    Warn "Pak file >500MB, Engine assets may have been pulled in. Check Additional Asset Dirs to Cook."
}

Step "5/6  Validate pak mount point, AssetRegistry.bin presence, and folder structure"

$listOut = & "$UnrealPak" "$pakOutPath" -List 2>&1 | Out-String

if ($LASTEXITCODE -ne 0) {
    Fail "UnrealPak -List failed"
}

$mountMatch = [regex]::Match($listOut, 'Mount point\s+(?<mp>\S+)')
$expectedMount = "$assetRegistryMount/"

if (-not $mountMatch.Success) {
    Warn "Could not parse 'Mount point' line from -List output. Will rely on folder-structure check only."
    $mountPoint = ""
} else {
    $mountPoint = $mountMatch.Groups['mp'].Value
    OK "Mount point: $mountPoint"
    if ($mountPoint -ne $expectedMount) {
        Fail "Mount point mismatch! Got '$mountPoint', expected '$expectedMount'. UnrealPak picks the longest common prefix as mount point. The expected value is the parent of FlySeek/ so that AssetRegistry.bin sits at the project root and UE auto-merges it."
    }
    OK "Mount point matches expected '$expectedMount'"
}

$pathRegex = '"(?<path>[^"]+\.(uasset|uexp|ubulk|umap|bin))"'
$matches   = [regex]::Matches($listOut, $pathRegex)
if ($matches.Count -eq 0) {
    Fail "UnrealPak -List parsed no asset paths. Pak file may be corrupted."
}

$paths = $matches | ForEach-Object { $_.Groups['path'].Value } | Sort-Object -Unique
OK "Pak internal entry count: $($paths.Count)"

$hasRegistry = $paths | Where-Object { $_ -eq "AssetRegistry.bin" } | Select-Object -First 1
if (-not $hasRegistry) {
    Fail "AssetRegistry.bin not at pak root! Without it, simListAssets() on Linux cannot see FlySeek assets."
}
OK "AssetRegistry.bin present at pak root (will be auto-merged by UE at mount time)"

$expectedFolders = @("Content/FlySeek/Animations/", "Content/FlySeek/Blueprints/", "Content/FlySeek/Characters/")
$missingFolders = @()
foreach ($folder in $expectedFolders) {
    $hit = $paths | Where-Object { $_ -like "*$folder*" } | Select-Object -First 1
    if (-not $hit) { $missingFolders += $folder }
}

$flatNonRegistry = $paths | Where-Object { $_ -notmatch '/' -and $_ -ne "AssetRegistry.bin" }
$flatCount = ($flatNonRegistry | Measure-Object).Count
if ($flatCount -gt 0) {
    Write-Host "    [first 5 flat entries (no subfolder, not AssetRegistry)]" -ForegroundColor Red
    $flatNonRegistry | Select-Object -First 5 | ForEach-Object { Write-Host "      $_" -ForegroundColor Red }
    Fail "Pak has $flatCount unexpected flat entries. PakList target paths were stripped of their folder structure (the 'bare filename' bug)."
}

if ($missingFolders.Count -gt 0) {
    Warn "Pak missing expected folders: $($missingFolders -join ', '). If you only delivered a subset of characters/animations, this is OK."
}

OK "All $($paths.Count) entries have proper structure"
Write-Host "    [first 5 entry examples (relative to mount point)]" -ForegroundColor Gray
$paths | Select-Object -First 5 | ForEach-Object { Write-Host "      $_" -ForegroundColor Gray }
Write-Host "    [full virtual path of first asset would be]" -ForegroundColor Gray
$firstAsset = $paths | Where-Object { $_ -ne "AssetRegistry.bin" } | Select-Object -First 1
Write-Host "      $mountPoint$firstAsset" -ForegroundColor Gray

Step "6/6  Generate manifest and stage deliverables"

$deliverDir = Join-Path $ProjectRoot "_deliver"
if (Test-Path $deliverDir) { Remove-Item $deliverDir -Recurse -Force }
New-Item -ItemType Directory -Path $deliverDir | Out-Null

Copy-Item $pakOutPath $deliverDir

$manifestPath = Join-Path $deliverDir "pak_manifest_v1.json"
$manifest = [ordered]@{
        version              = "1.1"
        ue_version           = "4.27.2"
        cross_toolchain      = "v19_clang-11.0.1-centos7"
        pak_internal_mount   = $expectedMount
        asset_content_root   = "$MountPrefix/"
        contains_asset_registry = ($hasRegistry -ne $null)
        in_place             = $true
        asset_count          = $paths.Count
        pak_size_mb          = [math]::Round($pakSize, 1)
        built_at             = (Get-Date -Format "yyyy-MM-ddTHH:mm:ssK")
        notes                = "Built by build_pak_overlay.ps1 v1.1. AssetRegistry.bin packed at pak root so UE merges it on mount; simListAssets() will see FlySeek BPs."
    }
$manifest | ConvertTo-Json -Depth 5 | Out-File $manifestPath -Encoding UTF8
OK "manifest: $manifestPath"

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host "All done. Deliverables are in:" -ForegroundColor Green
Write-Host "   $deliverDir" -ForegroundColor Green
Write-Host ""
Write-Host "   - $PakName.pak           ($([math]::Round($pakSize,1)) MB)" -ForegroundColor Green
Write-Host "   - pak_manifest_v1.json" -ForegroundColor Green
Write-Host ""
Write-Host "Send these 2 files to the FlySeek team, who will run:" -ForegroundColor Green
Write-Host "   bash flyseek_extend/scripts/deploy_pak_overlay.sh" -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Green
