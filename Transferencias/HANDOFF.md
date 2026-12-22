# HANDOFF — Transferências SC → Matriz
- Identificação: compras roxas 357 acima do marco verde 359/9605 com cotação em F2; brancas ignoradas. F7 exige Lucas SC ou Susana; F8/F4 conferem vínculo, SKU, quantidade e cobertura.
- Orçamento SC 07 → Matriz 9605, CC 39, mídia 42; custo da última NF, total e data/hora validados pelo fluxo. Solicitações manuais SQLite fora do Git; sem baixa automática.
- Layout centralizado em `layout.py`, com moldura real, âncoras esquerda/direita/topo/rodapé e grade extensível. Preserva tamanho da janela; bloqueia redimensionamento durante a execução.
- Consulta real confirmou mesmos 82 movimentos em 1366×720 (14 linhas) e 1301×769 (15 linhas), com primeira linha e filtros confirmados; nenhuma gravação no ERP.
- 59 testes locais passaram. F4 real ainda apresentou divergência de OCR; repetir F7→F4→F8 e compra nas duas dimensões, com Vendas visível e sem sobreposições.
- Homologar fluxo integrado e custo/orçamento em ambiente autorizado. Dados reais, capturas e temporários ficam fora do Git.
