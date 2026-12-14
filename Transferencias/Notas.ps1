function Read-NotaTransferencia([string]$Path, [string]$CnpjSC) {
    $config = [Xml.XmlReaderSettings]::new()
    $config.DtdProcessing = 'Prohibit'
    $config.XmlResolver = $null
    $config.MaxCharactersInDocument = 15000000
    $reader = [Xml.XmlReader]::Create($Path, $config)
    $doc = [xml]::new()
    try { $doc.Load($reader) } finally { $reader.Dispose() }
    $ns = [Xml.XmlNamespaceManager]::new($doc.NameTable)
    $ns.AddNamespace('n','http://www.portalfiscal.inf.br/nfe')
    $inf = $doc.SelectNodes('/n:nfeProc/n:NFe/n:infNFe',$ns)
    if ($inf.Count -ne 1) { throw 'Selecione um XML processado de NF-e com protocolo.' }
    $nf = $inf[0]
    $prot = $doc.SelectSingleNode('/n:nfeProc/n:protNFe/n:infProt',$ns)
    $key = [string]$prot.chNFe
    if ($key -notmatch '^[0-9]{44}$' -or $nf.Id -cne "NFe$key" -or $prot.cStat -ne '100' -or
        $nf.ide.mod -ne '55' -or $nf.ide.tpAmb -ne '1' -or $prot.tpAmb -ne '1' -or
        $nf.ide.tpNF -ne '1' -or $nf.ide.finNFe -ne '1' -or $nf.emit.CNPJ -ne $key.Substring(6,14) -or
        $nf.ide.nNF -notmatch '^[0-9]{1,9}$' -or $nf.ide.nNF.PadLeft(9,'0') -ne $key.Substring(25,9)) {
        throw 'Confira chave, protocolo e tipo da NF-e. O piloto aceita saída normal em produção com status 100.'
    }
    if ($CnpjSC -notmatch '^[0-9]{14}$' -or $nf.dest.CNPJ -cne $CnpjSC -or $nf.dest.enderDest.UF -ne 'SC') {
        throw 'Destinatário diferente da filial SC informada.'
    }
    if ($key.Substring(6,8) -eq $CnpjSC.Substring(0,8)) { throw 'Nota entre empresas da mesma raiz. Revise separadamente.' }
    function Read-DecimalXml([string]$s, [int]$places) {
        if ($s -notmatch ('^[0-9]{1,15}(\.[0-9]{1,'+$places+'})?$')) { throw 'Valor ou quantidade inválida.' }
        [decimal]::Parse($s,[cultureinfo]::InvariantCulture)
    }
    $sum = 0d
    $previous = 0
    $items = @(foreach ($line in $nf.SelectNodes('n:det',$ns)) {
        $p = $line.prod
         $previous++
        if ($line.nItem -cne [string]$previous -or !$p.cProd -or !$p.uCom -or !$p.xProd -or $p.indTot -ne '1') {
            throw 'Item incompleto, fora da sequência ou excluído do total.'
        }
        $qty = Read-DecimalXml $p.qCom 4
        $price = Read-DecimalXml $p.vUnCom 10
        $value = Read-DecimalXml $p.vProd 2
        if ($qty -le 0 -or $price -le 0 -or $value -le 0 -or
            [decimal]::Round($qty*$price,2,[MidpointRounding]::AwayFromZero) -ne $value) {
            throw "Confira quantidade e valor do item $previous."
        }
        $sum += $value
        [pscustomobject]@{Item=$previous; Fornecedor=$p.cProd; Produto=$p.xProd; Unidade=$p.uCom
            Quantidade=$qty; Unitario=$price; Total=$value; PedidoXML=[string]$p.xPed}
    })
    $total = Read-DecimalXml $nf.total.ICMSTot.vNF 2
    if (!$items.Count -or $sum -ne (Read-DecimalXml $nf.total.ICMSTot.vProd 2) -or $total -le 0) {
        throw 'Confira itens e totais de produtos da nota.'
    }
    [pscustomobject]@{Chave=$key; Numero=$nf.ide.nNF; Empresa=$nf.emit.xNome; Itens=$items; Produtos=$sum; Total=$total}
}

function Add-NotaTransferencia($Lote,$Nota) {
    if ($Lote.Contains($Nota.Chave)) { throw "NF $($Nota.Numero) já incluída neste lote." }
    $Lote.Add($Nota.Chave,$Nota)
}
