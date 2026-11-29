<#
.SYNOPSIS
    Automated Windows 10/11 64-bit Installer for Magic AI Audio Studio V1.0.
    Optimized for NVIDIA RTX 4090 Laptop GPU (16 GB VRAM) and 16 GB System RAM.
#>
param(
    [ValidateSet("minimal", "recommended", "full", "custom")]
    [string]$Mode = "",
    [switch]$SkipModelDownload
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "   Magic AI Audio Studio V1.0 — Automated Windows Installer " -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

if (-not $Mode) {
    Write-Host ""
    Write-Host "Select Installation Mode:" -ForegroundColor Yellow
    Write-Host "  [1] Minimal     (ACE-Step 1.5, Chatterbox, Demucs, Faster-Whisper)"
    Write-Host "  [2] Recommended (Minimal + RVC Singing VC + Ollama Lyrics LLM) [DEFAULT]"
    Write-Host "  [3] Full        (Recommended + ACE-Step XL, HeartMuLa, OpenVoice, F5-TTS, MusicGen)"
    $choice = Read-Host "Enter choice (1-3, default 2)"
    switch ($choice) {
        "1" { $Mode = "minimal" }
        "3" { $Mode = "full" }
        default { $Mode = "recommended" }
    }
}

Write-Host "`n[Step 1/7] Checking Windows OS, GPU, RAM, Disk, and Prerequisites..." -ForegroundColor Green
$os = Get-CimInstance Win32_OperatingSystem
Write-Host "OS: $($os.Caption) ($($os.Version))"
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader
} else {
    Write-Warning "NVIDIA GPU / nvidia-smi not detected. CPU fallback mode will be used where supported."
}

function Ensure-Tool($Cmd, $WingetId, $Label) {
    if (-not (Get-Command $Cmd -ErrorAction SilentlyContinue)) {
        Write-Warning "$Label ($Cmd) is not installed."
        if (Get-Command winget -ErrorAction SilentlyContinue) {
            $ans = Read-Host "Install $Label via official winget ($WingetId)? (Y/n)"
            if ($ans -ne "n") {
                winget install --id $WingetId -e --accept-source-agreements --accept-package-agreements
            }
        } else {
            Write-Warning "Please install $Label manually and re-run install.bat."
        }
    } else {
        Write-Host "  [OK] $Label found." -ForegroundColor Gray
    }
}

Ensure-Tool "python" "Python.Python.3.11" "Python 3.11"
Ensure-Tool "git" "Git.Git" "Git"
Ensure-Tool "ffmpeg" "Gyan.FFmpeg" "FFmpeg"
Ensure-Tool "node" "OpenJS.NodeJS.LTS" "Node.js LTS"

Write-Host "`n[Step 2/7] Creating Isolated Backend Virtual Environment (environments\env_backend)..." -ForegroundColor Green
$BackendVenv = Join-Path $Root "environments\env_backend"
if (-not (Test-Path $BackendVenv)) {
    python -m venv $BackendVenv
}
$BackendPy = Join-Path $BackendVenv "Scripts\python.exe"
& $BackendPy -m pip install --upgrade pip
& $BackendPy -m pip install -r (Join-Path $Root "requirements-backend.txt")

Write-Host "`n[Step 3/7] Running Hardware and Environment Checks..." -ForegroundColor Green
& $BackendPy (Join-Path $Root "hardware_check.py")
& $BackendPy (Join-Path $Root "environment_check.py")

Write-Host "`n[Step 4/7] Cloning Official AI Repositories and Creating Isolated Model Environments..." -ForegroundColor Green
$ReposDir = Join-Path $Root "repositories"
$EnvDir = Join-Path $Root "environments"
New-Item -ItemType Directory -Force -Path $ReposDir, $EnvDir | Out-Null

function Clone-IfMissing($Url, $FolderName) {
    $dest = Join-Path $ReposDir $FolderName
    if (-not (Test-Path $dest)) {
        Write-Host "  Cloning $Url -> $dest"
        git clone --depth 1 $Url $dest
    } else {
        Write-Host "  [OK] Repository $FolderName already cloned."
    }
    return $dest
}

# 4A. ACE-Step 1.5 (Primary Song Generator)
$aceRepo = Clone-IfMissing "https://github.com/ace-step/ACE-Step-1.5.git" "ACE-Step-1.5"
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "  Installing Astral uv for ACE-Step 1.5..."
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
}
$aceEnv = Join-Path $EnvDir "env_ace_step"
if (-not (Test-Path $aceEnv)) {
    python -m venv $aceEnv
    & (Join-Path $aceEnv "Scripts\python.exe") -m pip install --upgrade pip
    & (Join-Path $aceEnv "Scripts\python.exe") -m pip install -e $aceRepo
}

# 4B. Chatterbox (Instant Multilingual Voice Cloning)
$cbRepo = Clone-IfMissing "https://github.com/resemble-ai/chatterbox.git" "chatterbox"
$cbEnv = Join-Path $EnvDir "env_chatterbox"
if (-not (Test-Path $cbEnv)) {
    python -m venv $cbEnv
    & (Join-Path $cbEnv "Scripts\python.exe") -m pip install --upgrade pip
    & (Join-Path $cbEnv "Scripts\python.exe") -m pip install torch==2.6.0+cu124 torchaudio==2.6.0+cu124 --index-url https://download.pytorch.org/whl/cu124
    & (Join-Path $cbEnv "Scripts\python.exe") -m pip install -e $cbRepo
}

# 4C. Demucs v4 (Vocal & Stem Separation)
$demucsEnv = Join-Path $EnvDir "env_demucs"
if (-not (Test-Path $demucsEnv)) {
    python -m venv $demucsEnv
    & (Join-Path $demucsEnv "Scripts\python.exe") -m pip install --upgrade pip
    & (Join-Path $demucsEnv "Scripts\python.exe") -m pip install torch==2.6.0+cu124 torchaudio==2.6.0+cu124 --index-url https://download.pytorch.org/whl/cu124
    & (Join-Path $demucsEnv "Scripts\python.exe") -m pip install demucs==4.0.1 soundfile
}

# 4D. Faster-Whisper (Transcription & Subtitles)
$whisperEnv = Join-Path $EnvDir "env_whisper"
if (-not (Test-Path $whisperEnv)) {
    python -m venv $whisperEnv
    & (Join-Path $whisperEnv "Scripts\python.exe") -m pip install --upgrade pip
    & (Join-Path $whisperEnv "Scripts\python.exe") -m pip install faster-whisper ctranslate2
}

if ($Mode -in @("recommended", "full")) {
    # 4E. RVC v2 (Singing Voice Conversion & Training)
    $rvcRepo = Clone-IfMissing "https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI.git" "Retrieval-based-Voice-Conversion-WebUI"
    $rvcEnv = Join-Path $EnvDir "env_rvc"
    if (-not (Test-Path $rvcEnv)) {
        python -m venv $rvcEnv
        & (Join-Path $rvcEnv "Scripts\python.exe") -m pip install --upgrade pip
        & (Join-Path $rvcEnv "Scripts\python.exe") -m pip install torch==2.7.1+cu118 torchaudio==2.7.1+cu118 --index-url https://download.pytorch.org/whl/cu118
        & (Join-Path $rvcEnv "Scripts\python.exe") -m pip install faiss-cpu soundfile praat-parselmouth pyworld
    }
    Ensure-Tool "ollama" "Ollama.Ollama" "Ollama Local LLM"
}

if ($Mode -eq "full") {
    Clone-IfMissing "https://github.com/HeartMuLa/heartlib.git" "heartlib" | Out-Null
    Clone-IfMissing "https://github.com/myshell-ai/OpenVoice.git" "OpenVoice" | Out-Null
    Clone-IfMissing "https://github.com/SWivid/F5-TTS.git" "F5-TTS" | Out-Null
    Clone-IfMissing "https://github.com/facebookresearch/audiocraft.git" "audiocraft" | Out-Null
}

Write-Host "`n[Step 5/7] Building React Frontend..." -ForegroundColor Green
Push-Location (Join-Path $Root "frontend")
npm install
npm run build
Pop-Location

if (-not $SkipModelDownload) {
    Write-Host "`n[Step 6/7] Downloading Compatible Pretrained Model Weights (${Mode} mode)..." -ForegroundColor Green
    & $BackendPy (Join-Path $Root "download_models.py") --mode $Mode
}

Write-Host "`n[Step 7/7] Verifying Installation..." -ForegroundColor Green
& $BackendPy (Join-Path $Root "verify_installation.py")

Write-Host "`n============================================================" -ForegroundColor Green
Write-Host " Installation Complete! Double-click start.bat to launch.   " -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Green
