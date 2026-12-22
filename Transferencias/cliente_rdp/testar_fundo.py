"""Teste objetivo de uma seta em grade de consulta do cliente dedicado."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import captura as c
from remoto import ler, exigir, unico
from varredura import codigo_f2, linha_ativa


def janela_vendas(pid):
    janelas = [w for w in c.enum(0) if c.pid(w) == pid and c.u.IsWindowVisible(w)
               and c.info(w)[0] == 'RAIL_WINDOW']
    janela = unico(janelas)
    titulo = c.info(janela)[1].lower()
    exigir('intersig vendas' in titulo and 'filial sc' in titulo
           and 'gerenciador de faturamentos' in titulo, 'Abra somente a consulta do Vendas SC.')
    return janela


def ler_selecao(janela):
    a = c.capture(janela)
    exigir(a.size == (1301,769), 'Restaure o Vendas para o layout homologado.')
    exigir('Empresa' in ler(a,(0,107,400,158)) and 'Entrada' in ler(a,(975,152,1200,201)),
           'Aba de consulta nao confirmada.')
    return linha_ativa(a), codigo_f2(a)


def testar():
    host = unico(w for w in c.enum(0) if c.u.IsWindowVisible(w)
                 and c.info(w)[1] == 'Cliente RDP de teste - Vendas')
    pid = c.pid(host)
    vendas = janela_vendas(pid)
    y, codigo = ler_selecao(vendas)
    exigir(y in range(240,534,21), 'Selecione uma linha da grade antes da ultima linha visivel.')
    frente = c.u.GetForegroundWindow()
    exigir(frente and c.pid(frente) != pid, 'Deixe outro programa em primeiro plano.')
    botao = unico(w for w in c.enum(host) if c.info(w)[1] == 'Testar seta em 8 s' and c.u.IsWindowEnabled(w))
    exigir(c.u.PostMessageW(botao, 0xf5, 0, 0), 'Nao foi possivel agendar o teste.')  # BM_CLICK
    foco_preservado = True
    for _ in range(95):
        time.sleep(.1)
        atual = c.u.GetForegroundWindow()
        foco_preservado &= bool(atual) and c.pid(atual) != pid
    exigir(janela_vendas(pid) == vendas, 'Janela de consulta alterada.')
    y2, codigo2 = ler_selecao(vendas)
    mudou = y2 == y+21 and codigo2 != codigo
    print(f'Movimento de consulta avancou: {mudou}; foco externo preservado: {foco_preservado}')
    return 0 if mudou and foco_preservado else 1


if __name__ == '__main__':
    try:
        sys.exit(testar())
    except ValueError as erro:
        print(erro)
        sys.exit(1)
