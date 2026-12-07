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
$layout.RowCount = 6
foreach ($height in 10, 47, 7, 20, 8, 8) {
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

$destination = [System.Windows.Forms.FlowLayoutPanel]::new()
$destination.Dock = 'Fill'
$destination.WrapContents = $false
$orderLabel = [System.Windows.Forms.Label]::new()
$orderLabel.Text = 'Pedido no Vendas'
$orderLabel.AutoSize = $true
$orderLabel.Margin = [System.Windows.Forms.Padding]::new(3, 6, 3, 0)
$orderNumber = [System.Windows.Forms.TextBox]::new()
$orderNumber.Width = 85
$orderNumber.MaxLength = 16
$confirmLine = [System.Windows.Forms.CheckBox]::new()
$confirmLine.Text = 'Conferi a linha do pedido para o item XML selecionado'
$confirmLine.AutoSize = $true
$destination.Controls.AddRange(@($orderLabel, $orderNumber, $confirmLine))
$layout.Controls.Add($destination, 0, 4)

$footer = [System.Windows.Forms.FlowLayoutPanel]::new()
$footer.Dock = 'Fill'
$footer.WrapContents = $false
$fill = [System.Windows.Forms.Button]::new()
$fill.Text = 'Preencher no INTERSIG'
$fill.AutoSize = $true
$fill.Enabled = $false
$erpStatus = [System.Windows.Forms.Label]::new()
$erpStatus.Text = 'Informe o pedido e confira a linha aberta no Vendas.'
$erpStatus.AutoSize = $true
$erpStatus.Margin = [System.Windows.Forms.Padding]::new(12, 7, 0, 0)
$footer.Controls.AddRange(@($fill, $erpStatus))
$layout.Controls.Add($footer, 0, 5)

$pilotTimer = [System.Windows.Forms.Timer]::new()
$pilotTimer.Interval = 1000
$pilot = @{ Item = $null; Order = ''; Remaining = 0 }

function Update-FillButton {
    $item = if ($grid.CurrentRow) { $grid.CurrentRow.Tag }
    $fill.Enabled = $null -eq $pilot.Item -and $confirmLine.Checked -and
        $orderNumber.Text.Trim() -cmatch '\A[0-9]*[1-9][0-9]*\z' -and (Test-SeriesPilotItem $item)
}

$confirmLine.add_CheckedChanged({ Update-FillButton })
$orderNumber.add_TextChanged({
    $confirmLine.Checked = $false
    Update-FillButton
})

$grid.add_CurrentCellChanged({
    $item = if ($grid.CurrentRow) { $grid.CurrentRow.Tag }
    $serialList.Items.Clear()
    $copy.Enabled = $false
    $copy.Text = 'Copiar serial selecionado'
    $detail.Text = 'Seriais do item selecionado'
    $confirmLine.Checked = $false
    Update-FillButton
    if ($item) {
        $serialList.Items.AddRange([object[]]$item.Serials)
        $detail.Text = if ($item.Issues.Count) {
            'Item {0} · SKU {1} — {2}' -f $item.Line, $item.Code, ($item.Issues -join ' · ')
        }
        else {
            'Item {0} · SKU {1} — {2}' -f $item.Line, $item.Code, $item.Status
        }
        if ($item.CanUseSerials) { $serialList.SelectedIndex = 0 }
    }
})

$serialList.add_SelectedIndexChanged({
    $item = if ($grid.CurrentRow) { $grid.CurrentRow.Tag }
    $copy.Enabled = $item.CanUseSerials -and $serialList.SelectedIndex -ge 0
    $copy.Text = 'Copiar serial selecionado'
})

$copy.add_Click({
    $item = if ($grid.CurrentRow) { $grid.CurrentRow.Tag }
    if ($item.CanUseSerials -and $serialList.SelectedIndex -ge 0) {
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
    Update-FillButton
    if (-not $fill.Enabled) { return }

    try {
        Initialize-SeriesPilot
    }
    catch {
        [void][System.Windows.Forms.MessageBox]::Show($form, $_.Exception.Message,
            'Falha ao preparar o piloto', 'OK', 'Warning')
        return
    }

    $pilot.Item = $item
    $pilot.Order = $orderNumber.Text.Trim()
    $pilot.Remaining = 5
    $fill.Enabled = $false
    $open.Enabled = $false
    $grid.Enabled = $false
    $destination.Enabled = $false
    $confirmLine.Checked = $false
    $erpStatus.Text = 'No Vendas, pressione F2 na primeira célula Série vazia. 5 s'
    $pilotTimer.Start()
})

$pilotTimer.add_Tick({
    $pilot.Remaining--
    if ($pilot.Remaining -gt 0) {
        $erpStatus.Text = "No Vendas, pressione F2 na primeira célula Série vazia. $($pilot.Remaining) s"
        return
    }

    $pilotTimer.Stop()
    $icon = 'Information'
    try {
        Invoke-IntersigSeriesPilot $pilot.Item $pilot.Order
        $erpStatus.Text = 'Seriais conferidos no Vendas. Revise a janela antes de gravar.'
    }
    catch {
        $erpStatus.Text = $_.Exception.Message
        $icon = 'Warning'
    }
    finally {
        $pilot.Item = $null
        $open.Enabled = $true
        $grid.Enabled = $true
        $destination.Enabled = $true
        Update-FillButton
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
