# Transferências — identificação SC → Matriz
- Nova entrada: `Identificar Transferencias.cmd`; mantém o piloto XML anterior.
- Lista manual SQLite fora do Git, CRUD, data, SKU com zeros, consolidação por SKU e referências.
- Compra conferida na sessão tem referência única, recebido e já transferido; sem baixa automática.
- Triagem exige verde/saída 359/9605 com cotação e roxa/entrada para F7; ignora branca.
- Painel lê amostras da grade e abas; a varredura completa ainda não está integrada.
- Sessão remota indisponível no teste (usuário não pôde abrir); nenhum acesso de escrita ao ERP.
- Próxima frente: calibrar grade e rolagem, validar nomes/códigos F7, F8 múltiplos, Compra e F4.
- Reconciliar itens e transferências anteriores, comparar lista integral com conferência do operador.
- Testes: `python -B -m unittest discover -s Transferencias -p "test_*.py"`.
