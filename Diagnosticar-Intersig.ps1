param(
    [long]$AccessibilityWindow,
    [int]$OwnerProcessId,
    [string]$OutputPath
)

$ErrorActionPreference = 'Stop'

function Wait-IntersigSeriesWindow {
    param([int]$Seconds = 5)

    $timer = [Diagnostics.Stopwatch]::StartNew()
    while ($timer.Elapsed.TotalSeconds -lt $Seconds) {
        $window = [IntersigSeriesWindow]::GetForegroundWindow()
        $title = [IntersigSeriesWindow]::GetText($window)
        if ($title -match '^Séries do Produto cód\.\s*(?<Code>[0-9]+)\s*$') {
            $code = $Matches.Code
            $processId = [uint32]0
            [void][IntersigSeriesWindow]::GetWindowThreadProcessId($window, [ref]$processId)
            $owner = Get-Process -Id $processId -ErrorAction SilentlyContinue
            if ($owner.ProcessName -ieq 'VENDAS') {
                return @{ Window = $window; Code = $code; OwnerProcessId = $processId }
            }
        }
        Start-Sleep -Milliseconds 200
    }
    throw "A janela Séries do Produto não ficou em primeiro plano durante os $Seconds segundos."
}

function Get-SeriesAccessibilityInfo {
    param([IntPtr]$Window, [int]$ProcessId)

    Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
    try {
        $root = [System.Windows.Automation.AutomationElement]::FromHandle($Window)
        if ($root.Current.ProcessId -ne $ProcessId) {
            return 'A janela original do Vendas foi fechada ou substituída.'
        }
        $focus = [System.Windows.Automation.AutomationElement]::FocusedElement
        if ($focus -and $focus.Current.ProcessId -eq $ProcessId) {
            'Controle com foco: {0} / {1}' -f $focus.Current.ClassName, $focus.Current.ControlType.ProgrammaticName
        }
        'Controles de acessibilidade (classe, tipo e padrões):'
        $controls = $root.FindAll(
            [System.Windows.Automation.TreeScope]::Descendants,
            [System.Windows.Automation.Condition]::TrueCondition
        )
        $controls | Select-Object -First 120 | ForEach-Object {
            $info = $_.Current
            $patterns = $_.GetSupportedPatterns() | ForEach-Object { $_.ProgrammaticName }
            '{0} / {1} / {2}' -f $info.ClassName, $info.ControlType.ProgrammaticName, ($patterns -join ', ')
        }
    }
    catch {
        'A leitura de acessibilidade não ficou disponível.'
    }
}

function Add-SeriesAccessibilityReport {
    param([hashtable]$Target, [string]$ReportPath)

    $workerPath = $ReportPath + '.uia'
    $arguments = '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "{0}" -AccessibilityWindow {1} -OwnerProcessId {2} -OutputPath "{3}"' -f
        $PSCommandPath, $Target.Window.ToInt64(), $Target.OwnerProcessId, $workerPath
    $worker = $null
    try {
        $worker = Start-Process -FilePath (Join-Path $PSHOME 'powershell.exe') -ArgumentList $arguments -WindowStyle Hidden -PassThru
        if (-not $worker.WaitForExit(5000)) {
            if (-not $worker.HasExited) { $worker.Kill() }
            'Leitura de acessibilidade encerrada após 5 segundos.'
        }
        elseif ($worker.ExitCode -eq 0 -and [IO.File]::Exists($workerPath)) {
            Get-Content -LiteralPath $workerPath
        }
        else {
            'A leitura de acessibilidade não ficou disponível.'
        }
    }
    catch {
        'A leitura de acessibilidade não ficou disponível.'
    }
    finally {
        if ($worker) { $worker.Dispose() }
        if ([IO.File]::Exists($workerPath)) {
            Remove-Item -LiteralPath $workerPath -ErrorAction SilentlyContinue
        }
    }
}

if ($AccessibilityWindow) {
    Get-SeriesAccessibilityInfo -Window ([IntPtr]$AccessibilityWindow) -ProcessId $OwnerProcessId |
        Set-Content -LiteralPath $OutputPath -Encoding UTF8
    exit
}

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]::new($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host 'Clique com o botão direito em Diagnosticar Intersig.cmd e escolha Executar como administrador.'
    exit 1
}

Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

public static class IntersigSeriesWindow
{
    private delegate bool EnumChildProc(IntPtr window, IntPtr parameter);

    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();

    [DllImport("user32.dll")]
    public static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetWindowText(IntPtr window, StringBuilder text, int capacity);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetClassName(IntPtr window, StringBuilder text, int capacity);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int MessageBox(IntPtr window, string text, string caption, uint type);

    [DllImport("user32.dll")]
    private static extern bool EnumChildWindows(IntPtr parent, EnumChildProc callback, IntPtr parameter);

    [DllImport("user32.dll")]
    private static extern int GetDlgCtrlID(IntPtr window);

    public static string GetText(IntPtr window)
    {
        var text = new StringBuilder(256);
        GetWindowText(window, text, text.Capacity);
        return text.ToString();
    }

    public static string GetClass(IntPtr window)
    {
        var text = new StringBuilder(256);
        GetClassName(window, text, text.Capacity);
        return text.ToString();
    }

    public static string[] GetChildren(IntPtr parent)
    {
        var controls = new List<string>();
        EnumChildWindows(parent, (window, parameter) =>
        {
            controls.Add(string.Format("{0} / {1}", GetClass(window), GetDlgCtrlID(window)));
            return controls.Count < 120;
        }, IntPtr.Zero);
        return controls.ToArray();
    }

    public static void ShowResult(string text, bool success)
    {
        const uint topmost = 0x00040000;
        const uint setForeground = 0x00010000;
        const uint information = 0x00000040;
        const uint warning = 0x00000030;
        MessageBox(IntPtr.Zero, text, "Diagnóstico do INTERSIG",
            topmost | setForeground | (success ? information : warning));
    }
}
'@

try {
    Write-Host 'Volte à janela Séries do Produto no Vendas. O diagnóstico aguarda por até 5 segundos.'
    $target = Wait-IntersigSeriesWindow
    Write-Host 'Janela encontrada. Coletando informações da grade.'
    $path = Join-Path $env:TEMP ('Diagnostico-Intersig-{0:yyyyMMdd-HHmmss-fff}.txt' -f (Get-Date))
    @(
        'Produto: {0}' -f $target.Code
        'Classe da janela: {0}' -f [IntersigSeriesWindow]::GetClass($target.Window)
        'Controles nativos (classe e identificador):'
        [IntersigSeriesWindow]::GetChildren($target.Window)
    ) | Set-Content -LiteralPath $path -Encoding UTF8
    Add-SeriesAccessibilityReport -Target $target -ReportPath $path | Add-Content -LiteralPath $path -Encoding UTF8
    Write-Host "Diagnóstico salvo em $path"
    [IntersigSeriesWindow]::ShowResult("Diagnóstico salvo.`n`n$path", $true)
}
catch {
    Write-Host $_.Exception.Message
    [IntersigSeriesWindow]::ShowResult($_.Exception.Message, $false)
    exit 1
}
