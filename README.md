# Automação de Seriais NF-e & Transferências (INTERSIG)

Conjunto de scripts e painéis locais em PowerShell, C# e Python para reduzir trabalho manual com leitura/preenchimento de números de série de NF-e e conferência de transferências XML no ERP INTERSIG.

## Prévia

![Transferências SC → Matriz — Solicitações manuais](docs/screenshots/transferencias-solicitacoes.png)

## O que tem neste projeto
- **Seriais de NF-e:** `Abrir Seriais.cmd`, `Seriais.ps1`, `Ler-Nfe.ps1`, `Preencher-Intersig.ps1`, `IntersigSeriesPilot.cs`, `Testar-Seriais.ps1`.
- **Diagnóstico:** `Diagnosticar Intersig.cmd`, `Diagnosticar-Intersig.ps1`.
- **Transferências XML:** pasta `Transferencias/` (leitura passiva, triagem, painel e testes sintéticos).
- **`INDICE.md`:** mapa técnico de manutenção e pontos de entrada.

## Como rodar em casa
1. **Edição e testes sintéticos:** funcionam localmente sem acesso ao ERP.
   ```cmd
   cd Transferencias
   python -B -m unittest discover -v
   ```
2. **Testes reais na tela do Vendas/INTERSIG:** exigem acesso ao ambiente da empresa (TS/VPN).
3. **Nota de retomada (privada):** `Transferencias/RETOMADA.md` é mantida fora deste repositório público, no repositório privado `TascaXD/arquivos-privados-trabalho` (em `intersig/`).

## Para assistentes de IA (Codex / Antigravity)
- Leia `INDICE.md` antes de editar.
- Não altere nomes de arquivos ou scripts existentes (os `.cmd` locais dependem deles).
- Nunca commite XMLs reais, PDFs, `RETOMADA.md`, credenciais ou arquivos `.env`.
