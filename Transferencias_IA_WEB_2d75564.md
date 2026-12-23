# Retomada do projeto INTERSIG — Transferências SC → Matriz

## Instrução para a próxima IA

Você é o responsável técnico pela automação de transferências do INTERSIG, em português. Leia `Transferencias/HANDOFF.md` e os arquivos pertinentes do ZIP. O projeto original está em `C:\Users\Master\Documents\ChatGPT\intersig\Transferencias`, commit local `2d75564`. O ambiente operacional é Windows com Vendas RemoteApp, e o ponto de entrada atual é `Criar Transferencia.cmd`. Economize tokens e preserve as regras de negócio e os testes existentes.

O objetivo imediato é corrigir a etapa de consulta dos pedidos de compra já faturados e completar a leitura automática das entradas até obter uma lista confiável para o orçamento SC → Matriz. A adaptação de resolução já funcionou para o usuário e deve ser preservada. Durante qualquer teste real, execute exclusivamente consultas. Não salve orçamento, aprove, separe, fature, grave pedidos ou altere dados do ERP.

## O que já funciona

- `layout.py` centraliza a geometria usando as faixas verdes e a moldura real, com âncoras e grade extensível. Consulta real validada em 1301 × 769 e 1366 × 720, incluindo filtro da filial e seleção da primeira linha. A execução para se a janela mudar de tamanho durante a automação.
- A última execução do usuário percorreu o Gerenciador de Faturamentos, identificou o marco F2 com cotação, as três saídas 359 mais recentes sem cotação, as entradas elegíveis e os vendedores F7. Dois registros com outro responsável foram descartados e cinco registros de Susana ficaram em revisão.
- O commit contém 59 testes unitários aprovados. O OCR usa Windows WinRT via bibliotecas locais (`captura.py`), PIL/Pillow e Win32. A interface Tkinter e o driver de orçamento já existem. O driver de orçamento também utiliza PyAutoGUI e pytesseract; essa etapa ainda carece de homologação real.

## Prioridade 1 — Compra, lâmpada e pedidos faturados

O usuário relata que `Criar Transferencia.cmd` avançou até a lâmpada da tela de pedidos de compra, usada para pesquisar pedido já faturado e ler observações, e parou nessa etapa.

- Fluxo: `transferencia_ui.py` → `fluxo_transferencia.py` → `busca_automatica.buscar()` → `Remoto.compras()` / `Remoto.pedido()` → `detalhes.ler_compra()` → `fluxo_identificacao.identificar()`.
- Em `remoto.py`, `compras()` abre Pedidos de Compra, confirma a tela, seleciona a lista e usa a posição da lâmpada de pesquisa calibrada. `pedido()` confirma o estado, clica no campo do número, digita, consulta e exige resultado único. `verificar()` exige a janela esperada e bloqueia diálogos de mesma sessão; não presuma que a lâmpada seja um diálogo benigno até reproduzir e identificar seu título, classe, proprietário, campos e comportamento.
- Em `busca_automatica.py`, o `ValueError` da consulta é transformado em revisão e `compras_abertas` volta a `False`. Investigue a recuperação de estado entre pedidos, especialmente após um diálogo esperado ou erro, evitando reutilizar filtros/resultados do pedido anterior.
- Reproduza primeiro com um pedido já faturado conhecido. Confirme o fluxo manual da lâmpada, se há popup/modal ou pesquisa expandida, qual campo recebe o número, como confirmar e como voltar. Se a pesquisa abriu um diálogo esperado, trate apenas esse diálogo específico, com validação de identidade e ação de consulta. Preserve a rejeição de outros diálogos.
- Para aceitar o resultado, confirme o número na coluna própria, resultado único, filial 07, fornecedor correspondente e as duas observações. Falha de OCR, vínculo ou destino deve permanecer como revisão. Teste sequência de pelo menos dois pedidos e recuperação após falha.

## Prioridade 2 — F4 e F8: OCR e cobertura

O relatório real também mostra F4 com SKU reconhecido e quantidade ilegível em cinco entradas; uma delas apresentou linha de produto/identificador ilegível. Em uma entrada F8 não conseguiu confirmar lista completa; nas outras quatro encontrou um pedido vinculado.

- `detalhes.ler_f4()`, `_colunas_f4()`, `_quantidade_celula()` e `_fim_grade()` são pontos de investigação. Revise os limites das colunas conforme seus cabeçalhos, caracteres da célula selecionada, números decimais, consenso de leitura e indícios de fim de grade; preserve SKU/zeros iniciais e quantidade integral efetivamente recebida.
- `detalhes.ler_f8()` deve confirmar todos os pedidos vinculados, inclusive múltiplos. Não aceitar o primeiro resultado diante de contagem divergente, duplicidade ou possível rolagem.
- Use capturas sintéticas ou do operador disponibilizadas para depurar e testes de regressão. Se a IA web não tiver acesso ao Vendas, solicite ao operador capturas da aba problemática e logs mínimos, sem credenciais ou dados desnecessários. Não declare homologação real sem evidência.

## Prioridade 3 — Mouse durante a consulta

O usuário observou que o ponteiro é teleportado a cada clique no Gerenciador de Faturamentos, atrapalhando o uso simultâneo do computador. Investigue uma solução.

- Atualmente `Remoto.clicar()` em `remoto.py` usa `WindowFromPoint`, `SetCursorPos` e `mouse_event`, com checagem de foco e tamanho. `Remoto.tecla()` usa entrada física. Isso explica o deslocamento visível do cursor.
- Investigações anteriores mostraram que `PrintWindow` podia capturar com janela encoberta, mas `PostMessage`/mensagens direcionadas a RemoteApp RAIL e `IHWindowClass` tinham resultados inconsistentes, sobretudo em menu, setas e rolagem. UI Automation não expôs descendentes úteis da janela remota. O clique físico foi escolhido por confiabilidade.
- Verifique se existe método de entrada dirigida à janela que funcione de forma comprovada sem mover o cursor global. Avalie menus, seleção da grade, navegação, F2/F4/F7/F8 e pesquisa de compra nos dois tamanhos; confirme cada ação por mudança observada. Se não houver solução confiável, avalie preservar/restaurar a posição do mouse com cuidado para concorrência com o operador, e deixe claro o eventual deslocamento transitório e a necessidade de foco. Nunca envie cliques a outra janela ou contorne as verificações de sessão, seleção e identidade.

## Prioridade 4 — Acelerar a varredura em lote

O operador observou que a automação vai descendo e subindo registro por registro, inclusive enquanto procura a NF de transferência com observações. Ele quer obter o máximo de informações da grade logo de cara, reduzindo cliques, rolagens e OCR repetido.

- Revise `varredura.Varredura.executar()`, `inicio_grade()`, `selecionar()`, `mover_grade()` e `abrir_aba()`; o fluxo atual seleciona registros sequencialmente e depois retorna aos candidatos para F7/F8/F4.
- Proponha uma varredura por páginas/trechos visíveis, com uma captura e uma leitura da grade por trecho, extraindo em lote identificação, data, destinatário/fornecedor, cor e posição de cada linha quando legíveis. Use rolagem por bloco com sobreposição, deduplicação por identidade e confirmação da ordem, do início, do limite e da cobertura até o marco. Confirme por seleção individual os campos que só existem em detalhes.
- Priorize abrir F2 das possíveis saídas verdes 359 para Matriz e localizar o marco; ignore as linhas brancas conforme a regra. Depois, trate as compras roxas elegíveis acima dele em uma ordem de navegação eficiente. Avalie recolher F7, F8 e F4 de cada registro confirmado na mesma passagem, evitando retornar à mesma posição várias vezes. Preserve a validação do registro em cada aba, as observações completas e as pendências quando a evidência faltar.
- Meça tempo, número de capturas e cliques antes/depois em uma consulta equivalente. Teste sobreposição de páginas, entradas no mesmo dia, grade parcialmente visível, rolagem, ausência de marco, OCR ambíguo e registros duplicados. A otimização só é aceita se produzir a mesma seleção e cobertura comprovada do procedimento atual.

## Evidência da última execução (resumo anonimizado)

| Tipo de entrada | Quantidade | Resultado observado |
|---|---:|---|
| Outro responsável | 2 | Descartadas corretamente após F7 |
| Susana, com F8 ilegível | 1 | F8 sem lista completa; F4 quantidade e linha ilegíveis |
| Susana, com pedido F8 identificado | 4 | Compra: número não confirmado e sessão mudou ou há diálogo aberto; F4 quantidade ilegível |

Mensagens do app: “Compra: Sessão mudou ou há diálogo aberto.”; “Compra [pedido]: número do pedido não confirmado.”; “F8 sem lista completa e inequívoca de pedidos.”; “F4 sem lista completa de produtos recebidos.”; “F8: Nenhum pedido vinculado legível.”; “F8: Itens ou pedidos ausentes, duplicados ou ocultos por rolagem.”; “F4: Quantidade de item ilegível; SKU disponível para revisão.”; “F4: Linha de produto com item ou SKU ilegível.”

O relatório original contém números de documentos, SKUs e nomes de colaboradores. O resumo preserva os sintomas sem replicar identificadores operacionais; o usuário poderá fornecer o relatório original ou um exemplo específico para reprodução, se necessário.

## Regras que devem permanecer

- Marco = saída verde 359, destino Matriz 9605, cotação confirmada nas observações F2. Considerar somente entradas roxas 357 acima do marco pela quantidade integral; ignorar linhas brancas. F7 exige responsáveis Lucas SC ou Susana. F2 usa código interno; F4/F7/F8 usam o faturamento. Confirmar vínculos, fornecedor, filial, destino e cobertura integral; não inventar dados ilegíveis.
- Solicitações manuais em SQLite fora do Git; não baixar automaticamente. Orçamento SC 07 → Matriz 9605, CC 39, mídia 42, preservar vendedor atual, confirmar custo da última entrada, total e data/hora. Criação e gravação real requerem homologação posterior e autorização expressa.

## Testes e entrega

Execute no Windows, na raiz do projeto:

```cmd
python -B -m unittest discover -s Transferencias -p "test_*.py"
```

Critério de aceite: consultar o pedido faturado via lâmpada e observações sem parar, confirmar sequência de pedidos sem confundir identidades, corrigir F4/F8 sem relaxar validações, preservar o layout, executar regressões, investigar o ponteiro e reduzir o tempo de varredura com cobertura equivalente. Se a IA web só puder entregar código, fornecer arquivos completos modificados ou um patch aplicável, com instruções curtas de teste local. Atualizar `HANDOFF.md` com até 15 linhas. Commit local somente após validação, sem publicação remota.

O ZIP contém o código e testes Python e os dois lançadores atuais. A documentação histórica `Transferencias/README.md` inclui referências ao piloto e à antiga calibração fixa; o estado atual é o deste documento e do HANDOFF. Não inclui bibliotecas instaladas, banco SQLite, capturas, cache, credenciais ou piloto RDP experimental.
