function Read-NfeSerials {
    [CmdletBinding()]
    param([Parameter(Mandatory)][string]$Path)

    $settings = [System.Xml.XmlReaderSettings]::new()
    $settings.DtdProcessing = [System.Xml.DtdProcessing]::Prohibit
    $settings.XmlResolver = $null
    $stream = [System.IO.File]::OpenRead($Path)
    $reader = $null
    try {
        $reader = [System.Xml.XmlReader]::Create($stream, $settings)
        $xml = [System.Xml.XmlDocument]::new()
        $xml.Load($reader)
    }
    finally {
        if ($reader) { $reader.Dispose() }
        $stream.Dispose()
    }

    $ns = [System.Xml.XmlNamespaceManager]::new($xml.NameTable)
    $ns.AddNamespace('n', 'http://www.portalfiscal.inf.br/nfe')
    $invoice = $xml.SelectSingleNode('/n:NFe/n:infNFe | /n:nfeProc/n:NFe/n:infNFe', $ns)
    $details = if ($invoice) { $invoice.SelectNodes('n:det', $ns) }
    if (-not $details) {
        throw 'O XML precisa conter uma NF-e com pelo menos um item.'
    }

    $counts = [System.Collections.Generic.Dictionary[string,int]]::new([StringComparer]::Ordinal)
    $lineCounts = @{}
    $items = foreach ($detail in $details) {
        $line = $detail.GetAttribute('nItem')
        $lineNumber = if ($line -cmatch '\A[0-9]{1,3}\z' -and [int]$line -gt 0) { [int]$line }
        if ($null -ne $lineNumber) { $lineCounts[$lineNumber]++ }
        $code = $detail.SelectSingleNode('n:prod/n:cProd', $ns).InnerText
        $description = $detail.SelectSingleNode('n:prod/n:xProd', $ns).InnerText
        $quantityText = $detail.SelectSingleNode('n:prod/n:qCom', $ns).InnerText
        $quantity = 0d
        $validQuantity = [decimal]::TryParse(
            $quantityText, [Globalization.NumberStyles]::AllowDecimalPoint,
            [Globalization.CultureInfo]::InvariantCulture, [ref]$quantity
        ) -and $quantity -gt 0

        $additional = [string]$detail.SelectSingleNode('n:infAdProd', $ns).InnerText
        $suffix = $additional -split ';;', 2
        $serials = @()
        $malformed = $false
        if ($suffix.Count -eq 2) {
            $list = $suffix[1].Trim(' ') -replace ';\z', ''
            $hasList = [bool]$list.Trim(' ')
            $list = $list.TrimEnd(' ') -replace ',\z', ''
            if ($list.Trim(' ')) {
                $tokens = @($list -split ',' | ForEach-Object { $_.Trim(' ') })
                $malformed = '' -in $tokens -or $list.Contains(';')
                $serials = @($tokens | Where-Object { $_ -ne '' })
            }
            elseif ($hasList) {
                $malformed = $true
            }
            foreach ($serial in $serials) {
                if (-not $counts.ContainsKey($serial)) { $counts.Add($serial, 0) }
                $counts[$serial]++
            }
        }

        [pscustomobject]@{
            Line = $line
            LineNumber = $lineNumber
            Code = $code
            Description = $description
            Quantity = $quantity
            QuantityText = $quantityText
            Serials = $serials
            Status = ''
            CanUseSerials = $false
            Issues = @(
                if (-not $line) { 'Número do item ausente' }
                elseif ($line -cnotmatch '\A[1-9][0-9]{0,2}\z') { 'Número do item inválido' }
                if (-not $code) { 'Código ausente' }
                if (-not $validQuantity) { 'Quantidade inválida' }
                if ($malformed) { 'Lista de seriais malformada' }
                if ($serials -match '\p{Cc}') { 'Serial contém caractere de controle' }
                if ($serials.Count -and $validQuantity -and $serials.Count -ne $quantity) {
                    'Quantidade de seriais diferente da quantidade da nota'
                }
            )
        }
    }

    foreach ($item in $items) {
        if ($null -ne $item.LineNumber -and $lineCounts[$item.LineNumber] -gt 1) {
            $item.Issues += 'Número do item repetido na NF-e'
        }
        if ($item.Serials | Where-Object { $counts[$_] -gt 1 } | Select-Object -First 1) {
            $item.Issues += 'Serial duplicado na NF-e'
        }
        if ($item.Issues.Count) {
            $item.Status = 'Revisar'
        }
        elseif ($item.Serials.Count) {
            $item.Status = 'Conferido no XML'
            $item.CanUseSerials = $true
        }
        else {
            $item.Status = 'Sem seriais no XML'
        }
    }

    [pscustomobject]@{
        Number = $invoice.SelectSingleNode('n:ide/n:nNF', $ns).InnerText
        Items = @($items)
    }
}
