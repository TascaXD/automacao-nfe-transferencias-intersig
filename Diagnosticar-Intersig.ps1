$ErrorActionPreference = 'Stop'

function Get-IntersigSeriesControlInfo {
    param([IntPtr]$Window)

    $title = [IntersigSeriesWindow]::GetText($Window)
    if ($title -notmatch '^Séries do Produto cód\.\s*(?<Code>[0-9]+)\s*$') {
        throw 'Deixe a janela Séries do Produto em primeiro plano e tente novamente.'
    }
    $code = $Matches.Code
    $processId = [uint32]0
    [void][IntersigSeriesWindow]::GetWindowThreadProcessId($Window, [ref]$processId)
    if ((Get-Process -Id $processId).ProcessName -ine 'VENDAS') {
        throw 'A janela em primeiro plano não pertence ao Vendas.'
    }

    'Produto: {0}' -f $code
    'Classe da janela: {0}' -f [IntersigSeriesWindow]::GetClass($Window)
    'Controles nativos (classe e identificador):'
    [IntersigSeriesWindow]::GetChildren($Window) | Select-Object -First 120

    try {
        $root = [System.Windows.Automation.AutomationElement]::FromHandle($Window)
        $focus = [System.Windows.Automation.AutomationElement]::FocusedElement
        if ($focus -and $focus.Current.ProcessId -eq $processId) {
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

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]::new($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host 'Clique com o botão direito em Diagnosticar Intersig.cmd e escolha Executar como administrador.'
    exit 1
}

Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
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
}
'@

Write-Host 'Volte ao Vendas e selecione uma célula na coluna Série. A leitura começa em 10 segundos.'
Start-Sleep -Seconds 10
try {
    $report = Get-IntersigSeriesControlInfo -Window ([IntersigSeriesWindow]::GetForegroundWindow())
    $path = Join-Path $env:TEMP ('Diagnostico-Intersig-{0:yyyyMMdd-HHmmss-fff}.txt' -f (Get-Date))
    $report | Set-Content -LiteralPath $path -Encoding UTF8
    Write-Host "Diagnóstico salvo em $path"
}
catch {
    Write-Host $_.Exception.Message
    exit 1
}
