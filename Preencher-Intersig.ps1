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

function Open-SeriesPilotSelectedEditor {
    param($Session)

    if (-not [IntersigSeriesPilot]::HasEditorFocus($Session)) {
        Send-SeriesPilotKey $Session $Session.Grid '{F2}'
        if (-not (Wait-SeriesPilotStep { [IntersigSeriesPilot]::HasEditorFocus($Session) })) {
            throw 'O Vendas não abriu a próxima linha. Confira se há uma linha vazia visível para cada serial.'
        }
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
    param($Item, [bool]$AddRows)

    if (-not (Test-SeriesPilotItem $Item)) { throw 'O item selecionado não está apto para preenchimento.' }
    $confirmed = [System.Collections.Generic.List[string]]::new()
    $pending = $null
    $clipboardCaptured = $false
    $step = 'localizar a primeira célula'
    try {
        Initialize-SeriesPilot
        $session = [IntersigSeriesPilot]::Capture($Item.Code)
        $cell = Get-SeriesPilotEditor $session
        if ($AddRows -and $Item.Serials.Count -gt 1) {
            $step = 'inserir as linhas'
            [IntersigSeriesPilot]::AddEmptyRows($session, $cell, $Item.Serials.Count - 1)
            $step = 'voltar à primeira linha'
            if (-not [IntersigSeriesPilot]::HasEditorFocus($session) -or
                -not [IntersigSeriesPilot]::IsSamePosition($cell, (Get-SeriesPilotEditor $session))) {
                [IntersigSeriesPilot]::SelectCell($session, $cell)
            }
            $first = Open-SeriesPilotSelectedEditor $session
            [IntersigSeriesPilot]::RequireSamePosition($cell, $first)
            $cell = $first
        }
        $clipboard = [System.Windows.Forms.Clipboard]::GetDataObject()
        $clipboardCaptured = $true

        foreach ($serial in $Item.Serials) {
            $line = $confirmed.Count + 1
            if ($confirmed.Count) {
                $step = "abrir a linha $line"
                [IntersigSeriesPilot]::SelectNextCell($session, $cell)
                $next = Open-SeriesPilotSelectedEditor $session
                [IntersigSeriesPilot]::RequireNextCell($cell, $next)
                $cell = $next
            }

            $step = "preencher a linha $line"
            $pending = $serial
            $current = [IntersigSeriesPilot]::ReadText($session, $cell)
            if ($current.Length -eq 0) {
                [IntersigSeriesPilot]::Insert($session, $cell, $serial)
            }
            elseif (-not [string]::Equals($current, $serial, [StringComparison]::Ordinal)) {
                throw 'A célula contém um serial diferente. Confira a grade antes de continuar.'
            }
            if (-not [string]::Equals([IntersigSeriesPilot]::ReadText($session, $cell),
                $serial, [StringComparison]::Ordinal)) {
                throw 'O editor do Vendas não recebeu o serial completo.'
            }

            $step = "confirmar a edição da linha $line"
            Send-SeriesPilotKey $session $cell.Handle '{ENTER}'
            if (-not (Wait-SeriesPilotStep { -not [IntersigSeriesPilot]::HasEditorFocus($session) })) {
                throw 'O Vendas manteve a célula em edição.'
            }
            $step = "conferir o serial na linha $line"
            Confirm-SeriesPilotValue $session $cell $serial
            $confirmed.Add($serial)
            $pending = $null
        }
    }
    catch {
        $values = if ($confirmed.Count) { $confirmed -join ', ' } else { 'nenhum' }
        $detail = if ($pending) { " Confira $pending na grade antes de repetir." }
        $failure = $_.Exception
        if ($failure -is [System.Management.Automation.MethodInvocationException] -and $failure.InnerException) {
            $failure = $failure.InnerException
        }
        throw "$($failure.Message) Etapa: $step. Confirmados: $values.$detail"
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
