# HANDOFF — Transferências SC → Matriz

## Contexto e regras confirmadas (Etapa 1)
- Entrada anterior mantida: `Identificar Transferencias.cmd` (preserva o piloto XML).
- Lista manual SQLite fora do Git (`%LOCALAPPDATA%\Syma\Transferencias\solicitacoes.sqlite3`), CRUD, data, SKU com zeros, consolidação por SKU e referências; sem baixa automática.
- Regra confirmada: somente compras acima do marco da última transferência, pela quantidade integral (sem reconciliação de parciais). Nova busca substitui compras da anterior.
- Triagem exige verde/saída 359/9605 com cotação e roxa/transação 357 (Compra de mercadoria tributada) para F7; ignora branca. F7 identifica Lucas/Susana e sobe os movimentos conhecidos.
- F2 usa código interno; F4/F7/F8 usam número da coluna Faturamento. Cobertura exige sequência, contador ou fim visivelmente vazio.
- Caso real homologado isoladamente: varredura encontrou o marco e as cinco compras elegíveis, descartou dois vendedores diferentes e confirmou um SKU/quantidade para Matriz; resultado integrado anterior ainda marcou quatro revisões (homologação integrada de SC e divergências de fornecedor/OCR ainda pendentes).

## Feito e testado (Etapa 2 e UI simplificada)
- `solicitacoes.py`: campo `custo_unitario` em `CompraConfirmada` e `ultimo_custo_nf` em `Consolidado`.
- `detalhes.py`: `ItemF4` com `valor_unitario`/`total`, `LeituraF4` com `total_produtos` e leitura dinâmica de colunas da aba F4 com fallback.
- `orcamento.py`: fluxo direto SC (`07`) → Matriz (Cliente `9605`, CC `39`, Mídia `42`, preserva vendedor); valida data/hora do orçamento, SKU/qtd de tudo e último custo + soma total apenas dos itens vindos de NF.
- `fluxo_transferencia.py`: orquestra Etapa 1 + solicitações manuais + Etapa 2 (`DriverOrcamento`).
- `transferencia_ui.py` + `Criar Transferencia.cmd`: interface simples com aba `Criar transferência` e aba `Solicitações (Manual)` (apenas SKU e quantidade).
- `orcamento_remoto.py`: driver inicial baseado em OCR/texto (independe de resolução fixa `1301×769`).
- `test_orcamento.py`: testes unitários cobrindo total das NFs, data/hora e fluxo ponta a ponta.
- Testes locais: **56 aprovados** com `python -B -m unittest discover -s Transferencias -p "test_*.py"`; nenhuma gravação real no ERP até aqui.

## Limitações conhecidas (RDP em segundo plano)
- `PrintWindow` funcionou encoberto, mas cliques/menus oscilaram e setas/roda não avançaram com foco externo (`SendMessageTimeout`, `IHWindowClass`).
- UI Automation não expôs descendentes da janela RAIL; conexão existente não expôs COM `OBJID_NATIVEOM`.
- Piloto `cliente_rdp/` compila e inicializa `IMsRdpClientNonScriptable`, mas o gateway recusou após a senha (`50331656`, estendido `0`). Cliente convencional reaberto; detalhes em `cliente_rdp/PLAN.md`.

## Próximos passos
1. Testar `orcamento_remoto.py` contra o INTERSIG aberto e calibrar `ROTULOS`/offsets se algum campo não focar de primeira.
2. Ligar `CompraConfirmada.custo_unitario` e `total_nfs_esperado` no ponto onde `busca_automatica.py` / `varredura.py` chamam `ler_f4`.
3. Retomar homologação integrada da classificação de SC (quatro revisões pendentes da Etapa 1).
4. Etapas futuras (prints 16–29): finalizar orçamento (`F9`), separação (`F7`, setor `469`), faturamento de saída (transação `07/359`, série `07/093 - NE`, CC `39`, plano de contas `953`) e entrada na Matriz (`02`, transação `390`, plano de contas `953`).