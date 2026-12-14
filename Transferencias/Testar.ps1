$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\Painel.ps1" -Teste
$null = $notes.Handle
$path = [IO.Path]::GetTempFileName()
$key = '422612' + '11111111000111' + '55' + '001' + '000000123' + '1234567890'
$id = '22222222000322'
$xml = @"
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe"><NFe><infNFe Id="NFe$key">
<ide><mod>55</mod><tpAmb>1</tpAmb><nNF>123</nNF><tpNF>1</tpNF><finNFe>1</finNFe></ide>
<emit><CNPJ>11111111000111</CNPJ><xNome>Teste</xNome></emit>
<dest><CNPJ>$id</CNPJ><enderDest><UF>SC</UF></enderDest></dest>
<det nItem="1"><prod><cProd>0001</cProd><xProd>Teste</xProd><qCom>300</qCom><uCom>MT</uCom>
<vUnCom>13.6753</vUnCom><vProd>4102.59</vProd><indTot>1</indTot></prod></det>
<total><ICMSTot><vProd>4102.59</vProd><vNF>4200.00</vNF></ICMSTot></total>
</infNFe></NFe><protNFe><infProt><tpAmb>1</tpAmb><chNFe>$key</chNFe><cStat>100</cStat></infProt></protNFe></nfeProc>
"@
function Assert-Recusa($data,$pattern) {
    [IO.File]::WriteAllText($path,$data)
    try { Add-NotaTransferencia $lote (Read-NotaTransferencia $path $id) }
    catch { if ($_.Exception.Message -match $pattern) { return }; throw }
    throw "Faltou recusar por $pattern"
}
try {
    [IO.File]::WriteAllText($path,$xml)
    Add-NotaTransferencia $lote (Read-NotaTransferencia $path $id)
    Show-Lote
    if ($rows.Items.Count -ne 1 -or $rows.Items[0].SubItems[1].Text -cne '0001' -or
        $rows.Items[0].SubItems[5].Text -cne '13,6753' -or $lote[$key].Produtos -ne 4102.59d -or
        $lote[$key].Total -ne 4200d) { throw 'Falha na prévia' }
    Assert-Recusa $xml 'já incluída'
    Assert-Recusa ($xml.Replace($id,'22222222000122')) 'Destinatário'
    Assert-Recusa ($xml.Replace('13.6753','13.68')) 'valor do item'
    Assert-Recusa ($xml.Replace('<ICMSTot><vProd>4102.59','<ICMSTot><vProd>4000')) 'totais'
    Assert-Recusa ($xml.Replace('>100<','>101<')) 'protocolo'
    Assert-Recusa ($xml.Replace('>300<','>-1<')) 'inválida'
    Assert-Recusa ($xml.Replace('nItem="1"','nItem="2"')) 'sequência'
    $lote.Remove($notes.SelectedItems[0].Tag)
    Show-Lote
    if ($lote.Count -or $rows.Items.Count -or !$cnpj.Enabled) { throw 'Falha ao esvaziar' }
    '9 cenários passaram.'
} finally { $form.Dispose(); [IO.File]::Delete($path) }
