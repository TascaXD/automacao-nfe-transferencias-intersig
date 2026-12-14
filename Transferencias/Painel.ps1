param([switch]$Teste)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\Notas.ps1"
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()
$culture = [cultureinfo]'pt-BR'
$lote = [ordered]@{}
$form = [Windows.Forms.Form]::new()
$form.Text = 'Transferências Syma   /   Prévia local'
$form.ClientSize = [Drawing.Size]::new(1060,710)
$form.MinimumSize = [Drawing.Size]::new(1080,750)
$form.StartPosition = 'CenterScreen'
$form.BackColor = [Drawing.Color]::FromName('WhiteSmoke')
$form.Font = [Drawing.Font]::new('Segoe UI',10)
function New-Campo($type,$caption,$x,$y,$w,$h) {
    $c = New-Object "System.Windows.Forms.$type"
    $c.SetBounds($x,$y,$w,$h)
    $c.Text = $caption
    $form.Controls.Add($c)
    $c
}
$title = New-Campo Label 'Transferências    /    SC → Matriz' 22 16 600 40
$title.Font = [Drawing.Font]::new('Segoe UI',18,[Drawing.FontStyle]::Bold)
$title.ForeColor = [Drawing.Color]::FromArgb(22,55,82)
$null = New-Campo Label 'Somente leitura   •   Confirme o destino nas observações do pedido e verifique transferências anteriores no INTERSIG.' 24 60 1010 28
$null = New-Campo Label 'CNPJ da filial SC' 24 102 145 25
$cnpj = New-Campo TextBox '' 170 99 205 28
$add = New-Campo Button 'Adicionar XMLs' 390 91 175 40
$add.BackColor = [Drawing.Color]::FromArgb(0,100,95)
$add.ForeColor = [Drawing.Color]::White
$remove = New-Campo Button 'Retirar da prévia' 575 91 180 40
$reset = New-Campo Button 'Limpar lote' 765 91 145 40
$ler = New-Campo Button 'Ler Intersig' 917 91 120 40
$ler.Add_Click({
    try {
        $python = Join-Path $env:LOCALAPPDATA 'Python\pythoncore-3.14-64\pythonw.exe'
        Start-Process -FilePath $python -ArgumentList ('-B "' + $PSScriptRoot + '\leitor.py"') -WorkingDirectory $PSScriptRoot
    } catch { $status.Text = 'Falha ao iniciar o leitor. Confira a instalação do Python 3.14.' }
})
function New-Lista($y,$height,$headers,$widths) {
    $view = New-Campo ListView '' 24 $y 1012 $height
    $view.View = 'Details'
    $view.FullRowSelect = $true
    $view.MultiSelect = $false
    $view.HideSelection = $false
    $view.Anchor = 'Top,Left,Right'
    for ($i=0;$i -lt $headers.Count;$i++) { $null = $view.Columns.Add($headers[$i],$widths[$i]) }
    $view
}
$notes = New-Lista 147 170 @('NF-e','Emitente','Itens','Produtos (R$)','Nota (R$)','Chave') @(90,250,65,130,130,390)
$summary = New-Campo Label '' 24 328 1010 32
$summary.Font = [Drawing.Font]::new('Segoe UI',11,[Drawing.FontStyle]::Bold)
$null = New-Campo Label 'Itens da nota selecionada   •   Código e pedido do XML ainda sem vínculo com SKU e pedido internos.' 24 368 1010 28
$rows = New-Lista 398 223 @('Item','Cód. fornecedor','Descrição','Un.','Quantidade','Unitário (R$)','Total (R$)','Pedido XML') @(50,135,270,55,105,135,105,120)
$rows.Anchor = 'Top,Bottom,Left,Right'
$status = New-Campo Label 'Informe o CNPJ e selecione os XMLs. O lote fica na memória até fechar a janela.' 24 640 1010 60
$status.Anchor = 'Bottom,Left,Right'
function Show-Itens {
    $rows.Items.Clear()
    $remove.Enabled = $notes.SelectedItems.Count -gt 0
    if (!$remove.Enabled) { return }
    foreach ($p in $lote[$notes.SelectedItems[0].Tag].Itens) {
        $null = $rows.Items.Add([Windows.Forms.ListViewItem]::new([string[]]@(
            $p.Item,$p.Fornecedor,$p.Produto,$p.Unidade,$p.Quantidade.ToString('0.####',$culture),
            $p.Unitario.ToString('0.00########',$culture),$p.Total.ToString('N2',$culture),$p.PedidoXML)))
    }
}
function Show-Lote {
    $notes.Items.Clear()
    $sum = 0d
    $total = 0d
    foreach ($n in $lote.Values) {
        $sum += $n.Produtos
        $total += $n.Total
        $row = [Windows.Forms.ListViewItem]::new([string[]]@($n.Numero,$n.Empresa,$n.Itens.Count,
            $n.Produtos.ToString('N2',$culture),$n.Total.ToString('N2',$culture),$n.Chave))
        $row.Tag = $n.Chave
        $null = $notes.Items.Add($row)
    }
    $cnpj.Enabled = !$lote.Count
    $summary.Text = "Notas no lote    $($lote.Count)         Produtos    R$ $($sum.ToString('N2',$culture))         Total das NF-e    R$ $($total.ToString('N2',$culture))"
    if ($notes.Items.Count) { $notes.Items[0].Selected = $true }
    Show-Itens
}
$notes.Add_SelectedIndexChanged({ Show-Itens })
$remove.Add_Click({ $lote.Remove($notes.SelectedItems[0].Tag); Show-Lote; $status.Text='Nota retirada da prévia.' })
$reset.Add_Click({ $lote.Clear(); Show-Lote; $status.Text='Lote vazio.' })
$add.Add_Click({
    $id = $cnpj.Text -replace '[./ -]',''
    if ($id -notmatch '^[0-9]{14}$') { $status.Text='Confira os 14 dígitos do CNPJ da filial SC.'; return }
    $dialog = [Windows.Forms.OpenFileDialog]::new()
    $dialog.Filter = 'NF-e (*.xml)|*.xml'
    $dialog.Multiselect = $true
    if ($dialog.ShowDialog() -ne 'OK') { $dialog.Dispose(); return }
    $errorsFound = @(foreach ($file in $dialog.FileNames) {
        try { Add-NotaTransferencia $lote (Read-NotaTransferencia $file $id) }
        catch { [IO.Path]::GetFileName($file) + ' — ' + $_.Exception.Message }
    })
    $dialog.Dispose()
    Show-Lote
    $status.Text = "Arquivos ignorados nesta seleção: $($errorsFound.Count). Confira o lote. Totais do XML podem diferir do custo do INTERSIG."
    if ($errorsFound.Count) { $null = [Windows.Forms.MessageBox]::Show(($errorsFound -join [Environment]::NewLine),'Arquivos fora do lote') }
})
Show-Lote
if (!$Teste) { $null = $form.ShowDialog(); $form.Dispose() }
