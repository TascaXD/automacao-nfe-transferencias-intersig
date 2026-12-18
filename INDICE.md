# Índice de manutenção — INTERSIG

Antes de editar, consulte git status e o estado vigente em Transferencias/RETOMADA.md (material local, não versionar automaticamente). Use a skill operacoes-intersig-syma e somente a referência do assunto.

| Assunto | Pontos de entrada |
| --- | --- |
| Seriais | Seriais.ps1, Ler-Nfe.ps1, Preencher-Intersig.ps1, IntersigSeriesPilot.cs, Testar-Seriais.ps1 |
| Transferências XML | Transferencias/README.md, Notas.ps1, Painel.ps1, Testar.ps1 |
| Leitura passiva | Transferencias/captura.py, leitor.py, sessao.py, remoto.py, test_remoto.py |
| Seleção do marco | Transferencias/triagem.py, test_triagem.py, test_triagem_procedimento.py |

Na pasta Transferencias, execute `python -B -m unittest discover -v` para testes sintéticos. Dois testes de caracterização (test_lacuna_atual_*) verificam precisamente o comportamento incorreto atual da regra de cor, ausente do modelo real. As fixtures acrescentam cor para representar o procedimento vigente. Ao corrigir a regra, atualizar as expectativas para excluir linhas brancas e exigir marco verde. Marco excepcional informado pelo usuário e vínculo de nomes completos/códigos dos vendedores permanecem pendentes. Homologação de OCR e interface real pendente. Dados reais ficam fora do Git.
