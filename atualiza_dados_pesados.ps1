# PowerShell runner para garantir ambiente correto (.venv) e rede habilitada
$ErrorActionPreference = 'Stop'

# Vai para a pasta do projeto
Set-Location -Path $PSScriptRoot

# Caminho do Python da venv
$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

if (Test-Path $venvPy) {
    $pythonExe = $venvPy
} else {
    $pythonExe = "python"
}

# Habilita rede só para o job
$env:TESOURO_ALLOW_NETWORK = "1"

# Executa o job
& $pythonExe "atualiza_dados_pesados.py"

# Limpa a variável de ambiente
Remove-Item Env:TESOURO_ALLOW_NETWORK -ErrorAction SilentlyContinue

# Git auto-commit/push (opcional, igual ao .bat)
if (Test-Path ".git") {
    $status = git status --porcelain
    if ($status) {
        git add .
        $data = Get-Date -Format "yyyy-MM-dd HH:mm"
        git commit -m "Auto update dados pesados $data"
        git push
    }
}
