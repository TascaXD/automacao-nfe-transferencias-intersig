param([string]$Xml)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/Ler-Nfe.ps1"
. "$PSScriptRoot/Preencher-Intersig.ps1"
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()

$form = [System.Windows.Forms.Form]::new()
$form.Text = 'Seriais da NF-e'
$form.StartPosition = 'CenterScreen'
$form.ClientSize = [System.Drawing.Size]::new(980, 650)
$form.MinimumSize = [System.Drawing.Size]::new(680, 490)
$form.Font = [System.Drawing.Font]::new('Segoe UI', 10)

$layout = [System.Windows.Forms.TableLayoutPanel]::new()
$layout.Dock = 'Fill'
$layout.Padding = [System.Windows.Forms.Padding]::new(16)
$layout.ColumnCount = 1
$layout.RowCount = 5
foreach ($height in 13, 55, 7, 18, 7) {
    [void]$layout.RowStyles.Add([System.Windows.Forms.RowStyle]::new('Percent', $height))
}
$form.Controls.Add($layout)

$header = [System.Windows.Forms.FlowLayoutPanel]::new()
$header.Dock = 'Fill'
$header.WrapContents = $false
$open = [System.Windows.Forms.Button]::new()
$open.Text = 'Selecionar XML'
$open.AutoSize = $true
$summary = [System.Windows.Forms.Label]::new()
$summary.Text = 'Selecione o XML da NF-e.'
$summary.AutoSize = $true
$summary.Margin = [System.Windows.Forms.Padding]::new(12, 7, 0, 0)
$header.Controls.AddRange(@($open, $summary))
$layout.Controls.Add($header, 0, 0)

$grid = [System.Windows.Forms.DataGridView]::new()
$grid.Dock = 'Fill'
$grid.ReadOnly = $true
$grid.AllowUserToAddRows = $false
$grid.AllowUserToDeleteRows = $false
$grid.AllowUserToOrderColumns = $false
$grid.MultiSelect = $false
$grid.RowHeadersVisible = $false
$grid.SelectionMode = 'FullRowSelect'
$grid.AutoSizeRowsMode = 'AllCells'
$grid.BackgroundColor = [System.Drawing.SystemColors]::Window
foreach ($column in @(
    @{Name = 'line'; Text = 'Item'; Width = 46}
    @{Name = 'code'; Text = 'Código'; Width = 86}
    @{Name = 'product'; Text = 'Descrição'; Width = 150}
    @{Name = 'quantity'; Text = 'Quantidade'; Width = 102}
    @{Name = 'count'; Text = 'Seriais'; Width = 66}
    @{Name = 'status'; Text = 'Situação'; Width = 166}
)) {
    $index = $grid.Columns.Add($column.Name, $column.Text)
    $grid.Columns[$index].Width = $column.Width
    $grid.Columns[$index].SortMode = 'NotSortable'
}
$grid.Columns['product'].AutoSizeMode = 'Fill'
$grid.Columns['product'].MinimumWidth = 130
$grid.Columns['product'].DefaultCellStyle.WrapMode = 'True'
$layout.Controls.Add($grid, 0, 1)

$serialHeader = [System.Windows.Forms.Panel]::new()
$serialHeader.Dock = 'Fill'
$detail = [System.Windows.Forms.Label]::new()
$detail.Text = 'Seriais do item selecionado'
$detail.Dock = 'Fill'
$detail.TextAlign = 'MiddleLeft'
$copy = [System.Windows.Forms.Button]::new()
$copy.Text = 'Copiar serial selecionado'
$copy.AutoSize = $true
$copy.Dock = 'Right'
$copy.Enabled = $false
$serialHeader.Controls.Add($detail)
$serialHeader.Controls.Add($copy)
$layout.Controls.Add($serialHeader, 0, 2)

$serialList = [System.Windows.Forms.ListBox]::new()
$serialList.HorizontalScrollbar = $true
$serialList.IntegralHeight = $false
$serialList.Dock = 'Fill'
$serialList.Font = [System.Drawing.Font]::new('Consolas', 11)
$layout.Controls.Add($serialList, 0, 3)

$footer = [System.Windows.Forms.FlowLayoutPanel]::new()
$footer.Dock = 'Fill'
$footer.WrapContents = $false
$fill = [System.Windows.Forms.Button]::new()
$fill.Text = 'Preencher no INTERSIG'
$fill.AutoSize = $true
$fill.Enabled = $false
$erpStatus = [System.Windows.Forms.Label]::new()
$erpStatus.Text = 'Piloto disponível para um item conferido no XML.'
$erpStatus.AutoSize = $true
$erpStatus.Margin = [System.Windows.Forms.Padding]::new(12, 7, 0, 0)
$footer.Controls.AddRange(@($fill, $erpStatus))
$layout.Controls.Add($footer, 0, 4)

$pilotTimer = [System.Windows.Forms.Timer]::new()
$pilotTimer.Interval = 1000
$pilot = @{ Item = $null; Remaining = 0; AddRows = $false }

$grid.add_CurrentCellChanged({
    $item = if ($grid.CurrentRow) { $grid.CurrentRow.Tag }
    $serialList.Items.Clear()
    $copy.Enabled = $false
    $copy.Text = 'Copiar serial selecionado'
    $detail.Text = 'Seriais do item selecionado'
    $fill.Enabled = $null -eq $pilot.Item -and (Test-SeriesPilotItem $item)
    if ($item) {
        $serialList.Items.AddRange([object[]]$item.Serials)
        $detail.Text = if ($item.Issues.Count) {
            'Item {0} — {1}' -f $item.Code, ($item.Issues -join ' · ')
        }
        else {
            'Item {0} — {1}' -f $item.Code, $item.Status
        }
        if ($item.CanFill) { $serialList.SelectedIndex = 0 }
    }
})

$serialList.add_SelectedIndexChanged({
    $item = if ($grid.CurrentRow) { $grid.CurrentRow.Tag }
    $copy.Enabled = $item.CanFill -and $serialList.SelectedIndex -ge 0
    $copy.Text = 'Copiar serial selecionado'
})

$copy.add_Click({
    $item = if ($grid.CurrentRow) { $grid.CurrentRow.Tag }
    if ($item.CanFill -and $serialList.SelectedIndex -ge 0) {
        try {
            [System.Windows.Forms.Clipboard]::SetText(
                [string]$serialList.SelectedItem, [System.Windows.Forms.TextDataFormat]::UnicodeText
            )
            $copy.Text = 'Serial copiado'
        }
        catch {
            [void][System.Windows.Forms.MessageBox]::Show($form,
                'A área de transferência está indisponível. Tente copiar novamente.',
                'Falha ao copiar', 'OK', 'Warning')
        }
    }
})

$fill.add_Click({
    $item = if ($grid.CurrentRow) { $grid.CurrentRow.Tag }
    if (-not (Test-SeriesPilotItem $item)) { return }

    try {
        Initialize-SeriesPilot
    }
    catch {
        [void][System.Windows.Forms.MessageBox]::Show($form, $_.Exception.Message,
            'Falha ao preparar o piloto', 'OK', 'Warning')
        return
    }

    $message = @"
Produto $($item.Code) — $($item.Description)
$($item.Serials.Count) seriais

Depois de confirmar, você tem 5 segundos para voltar à janela de séries, selecionar a primeira célula da coluna Série do lote e pressionar F2.

Confira o resultado na janela antes de usar OK e Gravar.
"@
    if ($item.Serials.Count -gt 1) {
        $message += "`r`n`r`nClique em Sim se a grade abriu com uma única linha vazia. O app cria mais $($item.Serials.Count - 1) antes de preencher.`r`nClique em Não se as linhas já existem ou se você está retomando pela primeira linha."
        $answer = [System.Windows.Forms.MessageBox]::Show($form, $message,
            'Confirmar piloto do INTERSIG', 'YesNoCancel', 'Question')
    }
    else {
        $answer = [System.Windows.Forms.MessageBox]::Show($form, $message,
            'Confirmar piloto do INTERSIG', 'OKCancel', 'Question')
    }
    if ($answer -eq 'Cancel') { return }

    $pilot.Item = $item
    $pilot.Remaining = 5
    $pilot.AddRows = $answer -eq 'Yes'
    $fill.Enabled = $false
    $open.Enabled = $false
    $erpStatus.Text = 'Volte ao Vendas e abra a edição da célula com F2. 5 s'
    $pilotTimer.Start()
})

$pilotTimer.add_Tick({
    $pilot.Remaining--
    if ($pilot.Remaining -gt 0) {
        $erpStatus.Text = "Volte ao Vendas e abra a edição da célula com F2. $($pilot.Remaining) s"
        return
    }

    $pilotTimer.Stop()
    $icon = 'Information'
    try {
        Invoke-IntersigSeriesPilot $pilot.Item $pilot.AddRows
        $erpStatus.Text = 'Serial conferido no Vendas. Revise a janela antes de gravar.'
    }
    catch {
        $erpStatus.Text = $_.Exception.Message
        $icon = 'Warning'
    }
    finally {
        $pilot.Item = $null
        $open.Enabled = $true
        $selectedItem = if ($grid.CurrentRow) { $grid.CurrentRow.Tag }
        $fill.Enabled = Test-SeriesPilotItem $selectedItem
    }
    [void][System.Windows.Forms.MessageBox]::Show($form, $erpStatus.Text,
        'Resultado do preenchimento', 'OK', $icon)
})

function Show-Nfe {
    param([string]$Path)

    $grid.Rows.Clear()
    $summary.Text = 'Selecione o XML da NF-e.'
    try {
        $invoice = Read-NfeSerials -Path $Path
        $total = 0
        foreach ($item in $invoice.Items) {
            $row = $grid.Rows.Add($item.Line, $item.Code, $item.Description,
                $item.QuantityText, $item.Serials.Count, $item.Status)
            $grid.Rows[$row].Tag = $item
            $total += $item.Serials.Count
        }
        $summary.Text = 'NF-e {0}   |   Itens: {1}   |   Seriais: {2}' -f $invoice.Number, $invoice.Items.Count, $total
        $grid.CurrentCell = $null
        $grid.CurrentCell = $grid.Rows[0].Cells['code']
    }
    catch {
        [void][System.Windows.Forms.MessageBox]::Show($form, $_.Exception.Message,
            'Falha ao ler o XML', 'OK', 'Error')
    }
}

$open.add_Click({
    $dialog = [System.Windows.Forms.OpenFileDialog]::new()
    try {
        $dialog.Title = 'Selecionar XML da NF-e'
        $dialog.Filter = 'XML da NF-e (*.xml)|*.xml'
        if ($dialog.ShowDialog($form) -eq [System.Windows.Forms.DialogResult]::OK) {
            Show-Nfe $dialog.FileName
        }
    }
    finally {
        $dialog.Dispose()
    }
})

if ($Xml) { Show-Nfe $Xml }
try {
    [void]$form.ShowDialog()
}
finally {
    $pilotTimer.Dispose()
    $form.Dispose()
}
