function Test-SeriesPilotItem {
    param($Item)
    return $null -ne $Item -and $Item.CanFill -and $Item.Code -match '^[0-9]+$' -and
        $Item.Serials.Count -gt 0 -and $Item.Serials.Count -eq $Item.Quantity -and
        @($Item.Serials | Where-Object { $_ -match '[\x00-\x1f\x7f]' }).Count -eq 0
}

function Initialize-SeriesPilot {
    if ('IntersigSeriesPilot' -as [type]) { return }
    Add-Type -Path (Join-Path $PSScriptRoot 'IntersigSeriesPilot.cs')
}

function Get-SeriesPilotEditor {
    param($Session)
    [IntersigSeriesPilot]::RequireEditor($Session)
}

function Wait-SeriesPilotStep {
    param([scriptblock]$Condition)
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        if (& $Condition) { return $true }
        Start-Sleep -Milliseconds 30
    } while ($timer.ElapsedMilliseconds -lt 800)
    return $false
}

function Send-SeriesPilotKey {
    param($Session, [IntPtr]$Control, [string]$Key)

    [IntersigSeriesPilot]::RequireFocus($Session, $Control)
    [System.Windows.Forms.SendKeys]::SendWait($Key)
}

function Open-SeriesPilotEditor {
    param($Session)

    Send-SeriesPilotKey $Session $Session.Grid '{F2}'
    if (-not (Wait-SeriesPilotStep { [IntersigSeriesPilot]::HasEditorFocus($Session) })) {
        throw 'O Vendas não abriu a edição da célula Série.'
    }
    Get-SeriesPilotEditor $Session
}

function Confirm-SeriesPilotValue {
    param($Session, $Cell, [string]$Serial)

    [IntersigSeriesPilot]::SelectCell($Session, $Cell)
    $sequence = [IntersigSeriesPilot]::GetClipboardSequenceNumber()
    Send-SeriesPilotKey $Session $Session.Grid '^c'
    if (-not (Wait-SeriesPilotStep { [IntersigSeriesPilot]::GetClipboardSequenceNumber() -ne $sequence })) {
        throw 'A cópia de conferência da célula não foi concluída.'
    }
    [IntersigSeriesPilot]::RequireFocus($Session, $Session.Grid)
    $value = [System.Windows.Forms.Clipboard]::GetText([System.Windows.Forms.TextDataFormat]::UnicodeText)
    if (-not [string]::Equals($value, $Serial, [StringComparison]::Ordinal)) {
        throw 'O valor lido na grade é diferente do serial esperado.'
    }
}

function Invoke-IntersigSeriesPilot {
    param($Item)

    if (-not (Test-SeriesPilotItem $Item)) { throw 'O item selecionado não está apto para preenchimento.' }
    $confirmed = [System.Collections.Generic.List[string]]::new()
    $pending = $null
    $clipboardCaptured = $false
    try {
        Initialize-SeriesPilot
        $session = [IntersigSeriesPilot]::Capture($Item.Code)
        $cell = Get-SeriesPilotEditor $session
        $clipboard = [System.Windows.Forms.Clipboard]::GetDataObject()
        $clipboardCaptured = $true

        foreach ($serial in $Item.Serials) {
            if ($confirmed.Count) {
                Send-SeriesPilotKey $session $session.Grid '{DOWN}'
                $next = Open-SeriesPilotEditor $session
                [IntersigSeriesPilot]::RequireNextCell($cell, $next)
                $cell = $next
            }

            if ([IntersigSeriesPilot]::ReadText($session, $cell).Length) {
                throw 'A célula já contém um valor. Confira a grade antes de continuar.'
            }
            $pending = $serial
            [IntersigSeriesPilot]::Insert($session, $cell, $serial)
            if (-not [string]::Equals([IntersigSeriesPilot]::ReadText($session, $cell),
                $serial, [StringComparison]::Ordinal)) {
                throw 'O editor do Vendas não recebeu o serial completo.'
            }

            Send-SeriesPilotKey $session $cell.Handle '{ENTER}'
            if (-not (Wait-SeriesPilotStep { -not [IntersigSeriesPilot]::HasEditorFocus($session) })) {
                throw 'O Vendas manteve a célula em edição.'
            }
            Confirm-SeriesPilotValue $session $cell $serial
            $confirmed.Add($serial)
            $pending = $null
        }
    }
    catch {
        $values = if ($confirmed.Count) { $confirmed -join ', ' } else { 'nenhum' }
        $detail = if ($pending) { " Confira $pending na grade antes de repetir." }
        throw "$($_.Exception.GetBaseException().Message) Confirmados: $values.$detail"
    }
    finally {
        if ($clipboardCaptured) {
            try {
                if ($null -eq $clipboard) { [System.Windows.Forms.Clipboard]::Clear() }
                else { [System.Windows.Forms.Clipboard]::SetDataObject($clipboard, $true, 3, 30) }
            }
            catch {
                # Clipboard ownership can change while switching between apps.
            }
        }
    }
}
