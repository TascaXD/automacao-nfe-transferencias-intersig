# HANDOFF — Transferências SC → Matriz
- Identificação: compras roxas 357 acima do marco verde 359/9605 com cotação em F2; brancas ignoradas. F7 exige Lucas SC ou Susana; F8/F4 conferem vínculo, SKU, quantidade, valor unitário/total e cobertura.
- Orçamento SC 07 → Matriz 9605, CC 39, mídia 42 (via lupa `560,676`), *Busca custo da última entrada* e conferência de cliente, mídia, data/hora, itens e total. Solicitações manuais SQLite fora do Git; sem baixa automática.
- Layout multi-resolução centralizado em `layout.py` (1301×769 e 1366×720 preservados). Driver de orçamento (`orcamento_remoto.py`) usa `captura.py`, `layout.py`, `remoto.py` e OCR WinRT, sem PyAutoGUI/pytesseract nem `Ctrl+A`.
- Homologado ao vivo em 22/12: orçamento **1984037** gravado (`7/FILIAL SC`, cliente `9605`, vendedor `792`, mídia `42 CLIENTE ATIVO`, 5 itens, total `3.558,82`).
- Trava obrigatória implementada: `busca_automatica.py` + `fluxo_identificacao.py` propagam `valor_unitario` e `total_nfs_esperado`; `orcamento.py` bloqueia `gravar=True` se faltar custo unitário ou total esperado da NF de compra.
- `gravar=True` ativado em `transferencia_ui.py`; `gravar_orcamento()` trata diálogo `Bloqueado` (`_botoes_dialogo` prioriza faixa inferior ≥72% para evitar falso `NAO` no texto), aguarda fechamento da modal e lê o código no topo da grade `[Orçamentos]`.
- 85 testes unitários aprovados em 23/12 (`0.974s`).
- Implementado em `23/12` (conforme decisão do usuário):
  1. `varredura.py`: `total_fatura_grade()` lê a coluna **`Total Fatura`** (total com impostos da NF de compra) por consenso e grava em `RegistroGrade.total_fatura`.
  2. `busca_automatica.py`: `apresentar()` soma `Total Fatura` das NFs confirmadas em `total_nfs_esperado` (mantendo a trava obrigatória se não for confirmado).
  3. `orcamento.py`: `conferir_itens_tela()` deixou de exigir igualdade com `F4 → Valor unitário`; mantém SKU, quantidade, custo `> 0`, subtotal coerente e conferência do **Total da NF de compra** (`Total Fatura`) contra o orçamento após *Busca custo da última entrada*.
  4. `remoto.py`: `escolher()` ignora tooltips passageiros quando houver mais de uma janela aberta e identifica o menu pela opção procurada (`ignorar_extras=True` em `clicar()`/`verificar()`).
  5. `orcamento_remoto.py`: `_sku_na_grade()` agora tem fallback na coluna isolada `Código` `(60, 290, 152, 560)` com borda branca de `12px` para não confundir a divisória vertical com `'1'` na linha azul (`'545271'` → `'54527'`).
- Validações reais em `23/12` (`gravar=False`):
  - `task-700`: Etapa 2 completa com os 5 itens (`39736`, `44946`, `47854`, `54526`, `54527`), mídia `42`, *Busca custo da última entrada* e conferência final em `49,2s` sem travar.
  - `task-763`: Etapa 1 identificou o marco novo na linha 1 em `6,6s` (85 movimentos); Etapa 2 inseriu os 4 itens manuais (`44946`, `47854`, `54526`, `54527`) — onde detectamos e corrigimos o falso erro de `'545271'`.
  - `task-779`: travou apenas no foco do campo `Código` ao inserir `47854` (`lido: ''`), sem sujar outros campos; a trava de `CAIXA_CODIGO` protegeu corretamente.
- Save temporário (`Continuar (salvo)` / `.checkpoint_transferencia.json`) **mantido** por pedido do usuário.
- Pendente: testar uma execução completa real quando houver nova NF de compra confirmada (validando `Total Fatura` ao vivo) e confirmar remoção do save temporário quando pronto.
