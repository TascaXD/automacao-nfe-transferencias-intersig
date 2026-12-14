# Transferências Syma

## Piloto SC → Matriz

Abra **Abrir Transferencias.cmd** no Windows. Informe o CNPJ da filial SC que recebeu a compra. Clique em **Adicionar XMLs** e selecione uma ou mais NF-e de fornecedores. Selecione uma linha para consultar os itens. **Retirar da prévia** remove apenas a nota do lote em memória. Fechar a janela descarta o lote.

Compare com as entradas no Gerenciador de Faturamentos. Confira o pedido vinculado e o destino nas observações. Se estiver em branco, confirme com a compradora. Confira transferências anteriores, inclusive parciais. O destino no título é uma hipótese do piloto. A NF-e de compra identifica quem recebeu a compra, sem determinar o próximo destino.

O leitor exige XML processado de saída normal em produção com protocolo 100, destinatário informado em SC e emitente de outra raiz. Verifica itens, sequência, quantidade × unitário arredondada a centavos e soma dos produtos. Casos fora desse recorte exigem revisão. O total da NF-e é exibido separadamente e não determina o custo. A chave evita repetição só dentro do lote aberto. Não há consulta de cancelamento, verificação de assinatura, identificação de SKU interno, integração ao ERP ou gravação.

Para testar no Windows PowerShell, execute `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Testar.ps1` nesta pasta. Os dados de teste são fictícios.

## Plano de desenvolvimento de 14/12/2026

Um aplicativo com etapas independentes, histórico e retomada. Começar por SC → Matriz, validar SC → Corporativo e depois liberar as rotas da Matriz. Um perfil por origem e regras por destino e etapa. Ativar cada rota após comparar com o processo manual da equipe.

1. **Identificação em leitura.** Complementar o piloto XML com o leitor da Conferência de Compras na mesma sessão do Vendas. Consultar entradas desde a última transferência, confirmar filial, pedidos vinculados e observações. Agrupar por destino, vincular SKU e unidade sem perder zeros, tratar vários pedidos e transferências parciais. Sem evidência suficiente, exibir pendência. Conferir com o histórico do ERP antes de liberar cada item.
2. **Orçamento.** Origem detentora do estoque, cliente de destino, mídia 42. Em SC preservar o vendedor atual, sem impor 144. Conferir data e hora e buscar custo da última entrada após incluir todos os itens. Na Matriz usar vendedor 144 e custo médio com impostos. Reler cada linha e comparar quantidades, unidades, unitários e totais com a referência correta. Divergências bloqueiam avanço. Inicialmente o operador grava e o app confirma o registro.
3. **Pedido e separação.** Reabrir pelo identificador, conferir antes do F9 e acompanhar F7, setor e seriais. Integrar o leitor de seriais. Aprovação e confirmação física pela equipe.
4. **Faturamento assistido.** Conferir cliente, transação, pedido, valores após recálculo, frete, cotação, observações e plano de contas. Referência do exemplo SC → Matriz do Tasca com cliente 9605, saída 07/359, entrada 390 e plano 953. Validar configuração vigente por etapa antes de habilitar. Exigir decisão humana para emissão. Conferir saída e entrada no destino inclusive após cancelamento.

## Condições para avançar

- Preferir integração oficial se disponível. Validar leitura em segundo plano por tela. Nunca escrever diretamente no banco. Interromper em tela desconhecida, falha de leitura, troca de empresa ou aviso inesperado.
- Antes de automatizar gravações, registrar operador, horário, chave, item, quantidade, pedido e último estado confirmado. Coordenar reserva compartilhada entre operadores. Após queda ou timeout, reconciliar com o ERP antes de repetir. Sem confirmação, suspender.
- Testar em ambiente isolado com dados sintéticos, incluindo custos diferentes para o mesmo SKU, totais iguais com itens trocados, alteração concorrente, reimportação, queda após gravar e ausência da entrada correspondente. Validar cada etapa com o operador antes da próxima.
- Distribuir versão única com perfis, atualização controlada e possibilidade de voltar à versão anterior. Manter documentos, credenciais e registros operacionais fora do Git.
