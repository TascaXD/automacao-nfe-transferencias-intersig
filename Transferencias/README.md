# Transferências Syma

## Identificação assistida (Vendas remoto)

Abra **Identificar Transferencias.cmd**. Com o Vendas remoto na filial SC em janela restaurada de 1301 × 769, consulte a grade pelo período. O painel mostra apenas a página visível, com cores indicativas e imagem; role no Vendas e use **Ler página visível** novamente. Para F2, informe o código interno do movimento. Para F4, F7 ou F8, informe o número da coluna Faturamento da grade, abra a aba correspondente no Vendas e leia a amostra. Observe os campos completos e eventuais rolagens.

**Buscar transferências** percorre a grade a partir do início e procura a saída válida 359 para a Matriz com cotação. Acima do marco, considera apenas entradas roxas com transação 357 (Compra de mercadoria tributada), confirmada no Vendas remoto. A leitura de F7 começa da compra mais próxima do marco e confere Lucas ou Susana. Para essas entradas, o app consulta os vínculos F8/F2, os pedidos de compra e as observações de destino. O relatório apresenta o número da NF, o vendedor e as pendências por referência. Destinos Corporativo e SC explicitamente identificados são descartados. Somente itens de compras confirmadas para a Matriz entram pela quantidade integral de F4. **Revisar itens identificados** permite conferir período, destino, SKU e quantidade quando falta evidência. Não há baixa automática de solicitações.

Depois de conferir que a compra é posterior ao marco, os pedidos vinculados, destino, SKU interno e quantidade recebida, registre cada item com referência única de nota/item. A lista dessas compras fica em memória durante a sessão. Uma nova busca substitui as compras da consulta anterior. A prévia não comprova que todas as entradas foram analisadas.

Abra **Solicitações manuais e lista consolidada** para anotar SKU, quantidade e observação. A data é registrada automaticamente. Os registros podem ser editados ou excluídos e persistem localmente entre sessões em `%LOCALAPPDATA%\Syma\Transferencias\solicitacoes.sqlite3`. A prévia soma as quantidades recebidas das compras conferidas às solicitações, preservando os zeros iniciais do SKU e permitindo revisar referências. **Copiar SKU e quantidade** copia duas colunas separadas por tabulação para preparar o orçamento. Confira a indicação de resultado parcial antes de usar a lista. Nenhuma solicitação é baixada automaticamente nesta etapa.

A varredura automática e os leitores de F4/F8/Compra exigem evidências de identidade, fornecedor, contagem de registros e destino. A etapa usa a quantidade integral das compras elegíveis posteriores ao marco. Testes reais localizaram o marco e confirmaram o vínculo das abas em uma entrada, mas a consulta integral ainda apresenta bloqueios intermitentes de OCR e estado da sessão. Vínculos de pedidos e cobertura de produtos requerem homologação. A identificação de todas as compras pendentes continua sujeita à conferência do operador.

## Piloto SC → Matriz

Abra **Abrir Transferencias.cmd** no Windows. Informe o CNPJ da filial SC que recebeu a compra. Clique em **Adicionar XMLs** e selecione uma ou mais NF-e de fornecedores. Selecione uma linha para consultar os itens. **Retirar da prévia** remove apenas a nota do lote em memória. Fechar a janela descarta o lote.

Compare com as entradas posteriores à última transferência no Gerenciador de Faturamentos. Confira o pedido vinculado e o destino nas observações. Se estiver em branco, confirme com a compradora. O destino no título é uma hipótese do piloto. A NF-e de compra identifica quem recebeu a compra, sem determinar o próximo destino.

O leitor exige XML processado de saída normal em produção com protocolo 100, destinatário informado em SC e emitente de outra raiz. Verifica itens, sequência, quantidade × unitário arredondada a centavos e soma dos produtos. Casos fora desse recorte exigem revisão. O total da NF-e é exibido separadamente e não determina o custo. A chave evita repetição só dentro do lote aberto. Não há consulta de cancelamento, verificação de assinatura, identificação de SKU interno, vínculo automático com o ERP ou gravação.

Para testar no Windows PowerShell, execute `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Testar.ps1` nesta pasta. Os dados de teste são fictícios.

## Leitura passiva do Vendas

No painel, **Ler Intersig** abre uma janela independente. Não é necessário carregar XML. Use a mesma sessão Windows do Vendas, com a janela restaurada ou maximizada. Ela pode ficar atrás do leitor. A consulta roda em segundo plano após cada clique, sem enviar teclas ou alterar filtros.

1. No Gerenciador de Faturamentos, confira a entrada de SC e abra F8. Clique em **Ler tela aberta**. Compare o faturamento e o código sugerido com a primeira linha visível. Outros pedidos não são processados.
2. Em Compra → Orçamentos/Pedidos, filtre somente esse pedido e abra a lâmpada. Clique em **Ler tela aberta** novamente. Confira o código, a filial, as duas observações e a imagem original. OCR pode trocar dígitos e omitir palavras. Texto ausente ou duvidoso exige confirmação com a compradora.
3. Nova leitura F8 ou falha limpa a comparação anterior. Feche a janela para descartar os recortes. Não há varredura de entradas, busca automática, vínculo com XML ou decisão de destino.

Piloto no layout do tutorial em escala padrão. Requer Python 3.14 local em %LOCALAPPDATA%/Python/pythoncore-3.14-64, Pillow, Tk e bibliotecas WinRT de ~/Documents/Codex/ConferenciaIntersig/bibliotecas. Validado com capturas, pendente de homologação na janela real. Antes de distribuir, empacotar dependências e testar resolução, escala, múltiplas linhas e sessão remota.

## Plano de desenvolvimento de 14/12/2026

Um aplicativo com etapas independentes, histórico e retomada. Começar por SC → Matriz, validar SC → Corporativo e depois liberar as rotas da Matriz. Um perfil por origem e regras por destino e etapa. Ativar cada rota após comparar com o processo manual da equipe.

1. **Identificação em leitura.** Complementar o piloto XML com o leitor da Conferência de Compras na mesma sessão do Vendas. Consultar entradas posteriores à última transferência, confirmar filial, pedidos vinculados e observações. Agrupar por destino, vincular SKU e unidade sem perder zeros, tratar vários pedidos e somar as quantidades recebidas. Sem evidência suficiente, exibir pendência.
2. **Orçamento.** Origem detentora do estoque, cliente de destino, mídia 42. Em SC preservar o vendedor atual, sem impor 144. Conferir data e hora e buscar custo da última entrada após incluir todos os itens. Na Matriz usar vendedor 144 e custo médio com impostos. Reler cada linha e comparar quantidades, unidades, unitários e totais com a referência correta. Divergências bloqueiam avanço. Inicialmente o operador grava e o app confirma o registro.
3. **Pedido e separação.** Reabrir pelo identificador, conferir antes do F9 e acompanhar F7, setor e seriais. Integrar o leitor de seriais. Aprovação e confirmação física pela equipe.
4. **Faturamento assistido.** Conferir cliente, transação, pedido, valores após recálculo, frete, cotação, observações e plano de contas. Referência do exemplo SC → Matriz do Tasca com cliente 9605, saída 07/359, entrada 390 e plano 953. Validar configuração vigente por etapa antes de habilitar. Exigir decisão humana para emissão. Conferir saída e entrada no destino inclusive após cancelamento.

## Condições para avançar

- Preferir integração oficial se disponível. Validar leitura em segundo plano por tela. Nunca escrever diretamente no banco. Interromper em tela desconhecida, falha de leitura, troca de empresa ou aviso inesperado.
- Antes de automatizar gravações, registrar operador, horário, chave, item, quantidade, pedido e último estado confirmado. Coordenar reserva compartilhada entre operadores. Após queda ou timeout, reconciliar com o ERP antes de repetir. Sem confirmação, suspender.
- Testar em ambiente isolado com dados sintéticos, incluindo custos diferentes para o mesmo SKU, totais iguais com itens trocados, alteração concorrente, reimportação, queda após gravar e ausência da entrada correspondente. Validar cada etapa com o operador antes da próxima.
- Distribuir versão única com perfis, atualização controlada e possibilidade de voltar à versão anterior. Manter documentos, credenciais e registros operacionais fora do Git.
