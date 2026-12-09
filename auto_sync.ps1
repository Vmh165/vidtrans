param(
    [int]$IntervalSeconds = 5,
    [int]$DebounceSeconds = 5
)

$ErrorActionPreference = "Continue"
$repoPath = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $repoPath

Write-Host "==================================================" -ForegroundColor Cyan
Write-Host "  AUTO-SYNC GITHUB DANG CHAY: $repoPath" -ForegroundColor Cyan
Write-Host "  Kiem tra moi $IntervalSeconds giay | Nhan Ctrl+C de dung" -ForegroundColor Cyan
Write-Host "==================================================" -ForegroundColor Cyan

while ($true) {
    $status = git status --porcelain
    if ($status) {
        Write-Host "[$(Get-Date -Format 'HH:mm:ss')] Phat hien thay doi, cho $DebounceSeconds giay de gom file..." -ForegroundColor Yellow
        Start-Sleep -Seconds $DebounceSeconds

        git add -A
        $staged = git diff --cached --name-only
        if ($staged) {
            $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
            $changedFiles = ($staged -join ", ")
            if ($changedFiles.Length -gt 80) {
                $changedFiles = $changedFiles.Substring(0, 77) + "..."
            }
            $commitMsg = "Auto-update ($timestamp): $changedFiles"

            git commit -m $commitMsg
            if ($LASTEXITCODE -eq 0) {
                $hasRemote = git remote
                if ($hasRemote) {
                    Write-Host "[$(Get-Date -Format 'HH:mm:ss')] Dang day len GitHub..." -ForegroundColor Green
                    git push
                    if ($LASTEXITCODE -eq 0) {
                        Write-Host "[$(Get-Date -Format 'HH:mm:ss')] Da cap nhat GitHub thanh cong!" -ForegroundColor Green
                    } else {
                        Write-Host "[$(Get-Date -Format 'HH:mm:ss')] Loi khi git push. Kiem tra ket noi hoac quyen truy cap." -ForegroundColor Red
                    }
                } else {
                    Write-Host "[$(Get-Date -Format 'HH:mm:ss')] Da commit local (chua co remote 'origin')." -ForegroundColor DarkYellow
                }
            }
        }
    }
    Start-Sleep -Seconds $IntervalSeconds
}
