param([string]$XmlReal)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/Ler-Nfe.ps1"
. "$PSScriptRoot/Preencher-Intersig.ps1"
Add-Type -AssemblyName System.Drawing
Initialize-SeriesPilot

function Assert-Check {
    param([bool]$Passed, [string]$Message)
    if (-not $Passed) { throw $Message }
}

$xml = @'
<NFe xmlns="http://www.portalfiscal.inf.br/nfe"><infNFe><ide><nNF>1</nNF></ide>
<det nItem="1"><prod><cProd>101</cProd><qCom>1</qCom></prod><infAdProd>Fiscal;;0001-A,;</infAdProd></det>
<det nItem="2"><prod><cProd>101</cProd><qCom>1</qCom></prod><infAdProd>Fiscal;;0002-A,;</infAdProd></det>
<det nItem="3"><prod><cProd>103</cProd><qCom>1</qCom></prod><infAdProd>Fiscal;;A&#9;B,;</infAdProd></det>
<det nItem="4"><prod><cProd>104</cProd><qCom>1</qCom></prod><infAdProd>Fiscal;;C,;</infAdProd></det>
<det nItem="04"><prod><cProd>105</cProd><qCom>1</qCom></prod><infAdProd>Fiscal;;D,;</infAdProd></det>
<det><prod><cProd>106</cProd><qCom>1</qCom></prod><infAdProd>Fiscal;;E,;</infAdProd></det>
<det nItem="0"><prod><cProd>107</cProd><qCom>1</qCom></prod><infAdProd>Fiscal;;F,;</infAdProd></det>
<det nItem="8"><prod><cProd>108</cProd><qCom>1</qCom></prod><infAdProd>Fiscal;;G,,;</infAdProd></det>
<det nItem="9"><prod><cProd>109</cProd><qCom>1</qCom></prod><infAdProd>Fiscal;;G,;</infAdProd></det>
<det nItem="10"><prod><cProd>110</cProd><qCom>2</qCom></prod><infAdProd>Fiscal;;H,;</infAdProd></det>
<det nItem="11"><prod><cProd>111</cProd><qCom>1</qCom></prod><infAdProd>Fiscal;;,;</infAdProd></det>
</infNFe></NFe>
'@
$path = [IO.Path]::GetTempFileName()
try {
    [IO.File]::WriteAllText($path, $xml)
    $items = (Read-NfeSerials $path).Items
    Assert-Check ($items[0].Serials[0] -ceq '0001-A') 'Leading zeros were lost.'
    foreach ($item in $items[0..1]) {
        Assert-Check ($item.CanUseSerials -and (Test-SeriesPilotItem $item)) 'A valid XML line was rejected.'
    }
    foreach ($item in $items[2..10]) {
        $blocked = $item.Status -eq 'Revisar' -and -not $item.CanUseSerials -and -not (Test-SeriesPilotItem $item)
        Assert-Check $blocked "Invalid row enabled: $($item.Code)."
    }
}
finally {
    [IO.File]::Delete($path)
}

# Reproduce the rendered layout of the known Delphi grid without opening an order.
$verify = [IntersigSeriesPilot].GetMethod('VerifyGridImage', [Reflection.BindingFlags]'NonPublic,Static')
$image = [System.Drawing.Bitmap]::new(432, 285)
$graphics = [System.Drawing.Graphics]::FromImage($image)
$headerPen = [System.Drawing.Pen]::new([System.Drawing.Color]::FromArgb(120, 120, 120))
try {
    $graphics.Clear([System.Drawing.Color]::FromArgb(255, 255, 225))
    foreach ($x in 10, 102, 262, 292, 406) {
        $graphics.DrawLine([System.Drawing.Pens]::Gray, $x, 4, $x, 21)
    }
    $graphics.DrawLine($headerPen, 10, 22, 406, 22)
    $graphics.DrawLine([System.Drawing.Pens]::Silver, 10, 43, 406, 43)
    $first = [IntersigSeriesPilot+Bounds]@{ Left=103; Right=262; Top=23; Bottom=43 }
    $wrongColumn = [IntersigSeriesPilot+Bounds]@{ Left=11; Right=102; Top=23; Bottom=43 }
    $second = [IntersigSeriesPilot+Bounds]@{ Left=103; Right=262; Top=44; Bottom=64 }
    $capacity = $verify.Invoke($null, @($image, $first, 1))
    Assert-Check ($capacity -eq 11) 'Unexpected number of rows that fit in the grid.'
    $graphics.DrawLine([System.Drawing.Pens]::Silver, 10, 64, 406, 64)
    [void]$verify.Invoke($null, @($image, $first, 2))
    foreach ($cell in $first, $wrongColumn, $second) {
        $expectedRows = if ($cell.Top -eq $first.Top -and $cell.Left -eq $first.Left) { 1 } else { 2 }
        try {
            $verify.Invoke($null, @($image, $cell, $expectedRows))
            throw 'Grid verification accepted the wrong row, column or row count.'
        }
        catch [System.Management.Automation.MethodInvocationException] {
            if ($_.Exception.InnerException -isnot [System.InvalidOperationException]) { throw }
        }
    }
}
finally {
    $headerPen.Dispose()
    $graphics.Dispose()
    $image.Dispose()
}

if ($XmlReal) {
    $items = (Read-NfeSerials $XmlReal).Items
    Assert-Check ((($items | ForEach-Object { $_.Serials.Count }) -join ',') -eq '3,1,2,2,5,0') 'Unexpected counts in the sample NF-e.'
    Assert-Check (($items | Where-Object CanUseSerials).Count -eq 5) 'Unexpected items enabled in the sample NF-e.'
}
Write-Output 'Regressions passed.'
