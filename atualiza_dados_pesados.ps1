param(
    [switch]$Publicar
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

$venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (Test-Path -LiteralPath $venvPython) {
    $pythonCommand = $venvPython
    $pythonArguments = @()
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    $pythonCommand = 'py'
    $pythonArguments = @('-3')
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $pythonCommand = 'python'
    $pythonArguments = @()
} else {
    throw 'Python não encontrado. Abra o projeto no Codex para restaurar o ambiente.'
}

function Invoke-ProjectPython {
    param([Parameter(Mandatory = $true)][string[]]$Arguments)
    & $pythonCommand @pythonArguments @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "A etapa Python falhou com código $LASTEXITCODE."
    }
}

$previousNetwork = $env:TESOURO_ALLOW_NETWORK
$previousPythonUtf8 = $env:PYTHONUTF8
$previousPythonUnbuffered = $env:PYTHONUNBUFFERED
try {
    $env:TESOURO_ALLOW_NETWORK = '1'
    $env:PYTHONUTF8 = '1'
    $env:PYTHONUNBUFFERED = '1'
    Invoke-ProjectPython -Arguments @('atualiza_dados_pesados.py')
    Invoke-ProjectPython -Arguments @('verificar_dados.py', '--strict')
} finally {
    if ($null -eq $previousNetwork) {
        Remove-Item Env:TESOURO_ALLOW_NETWORK -ErrorAction SilentlyContinue
    } else {
        $env:TESOURO_ALLOW_NETWORK = $previousNetwork
    }
    if ($null -eq $previousPythonUtf8) {
        Remove-Item Env:PYTHONUTF8 -ErrorAction SilentlyContinue
    } else {
        $env:PYTHONUTF8 = $previousPythonUtf8
    }
    if ($null -eq $previousPythonUnbuffered) {
        Remove-Item Env:PYTHONUNBUFFERED -ErrorAction SilentlyContinue
    } else {
        $env:PYTHONUNBUFFERED = $previousPythonUnbuffered
    }
}

if (-not $Publicar) {
    Write-Host 'Atualização concluída e aprovada. Use -Publicar somente quando o GitHub estiver configurado.'
    exit 0
}

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw 'Git não encontrado; os dados foram atualizados, mas não publicados.'
}

git rev-parse --is-inside-work-tree *> $null
if ($LASTEXITCODE -ne 0) {
    throw 'Esta pasta ainda não está conectada a um repositório Git.'
}

git add -- data
git diff --cached --quiet
if ($LASTEXITCODE -eq 0) {
    Write-Host 'Nenhuma alteração de dados para publicar.'
    exit 0
}

$timestamp = Get-Date -Format 'yyyy-MM-dd HH:mm'
git commit -m "dados: atualização aprovada $timestamp"
if ($LASTEXITCODE -ne 0) {
    throw 'Não foi possível registrar os novos dados no Git.'
}
git push
if ($LASTEXITCODE -ne 0) {
    throw 'Os dados foram registrados localmente, mas o envio ao GitHub falhou.'
}

Write-Host 'Dados aprovados e enviados para publicação.'
