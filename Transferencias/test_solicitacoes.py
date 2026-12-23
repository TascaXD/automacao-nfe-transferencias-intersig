import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from solicitacoes import CompraConfirmada, Solicitacoes, consolidar


class TestSolicitacoes(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'pendencias.sqlite3'
        self.banco = Solicitacoes(self.path)

    def test_persistencia_edicao_e_exclusao(self):
        id = self.banco.add('00123', '3,5', 'Separar sexta')
        reaberto = Solicitacoes(self.path)
        p, = reaberto.list()
        self.assertEqual((p.sku, p.quantidade, p.observacao, p.data),
                         ('00123', Decimal('3.5'), 'Separar sexta', date.today().isoformat()))
        reaberto.update(id, '00123', '5', 'Chat')
        p, = self.banco.list()
        self.assertEqual((p.quantidade, p.observacao, p.data), (Decimal(5), 'Chat', date.today().isoformat()))
        reaberto.delete(id)
        self.assertEqual(self.banco.list(), [])

    def test_consolidacao_integral_e_solicitacoes_sem_compra(self):
        a = self.banco.add('00123', '2', 'Chat A')
        b = self.banco.add('00123', '3', 'Chat B')
        self.banco.add('123', '1', '')
        compras = [CompraConfirmada('00123', 10, 'NF 1 item 1'),
                   CompraConfirmada('00123', 4, 'NF 2 item 1')]
        linhas = consolidar(compras, self.banco.list())
        self.assertEqual([i.sku for i in linhas], ['00123', '123'])
        linha = linhas[0]
        self.assertEqual((linha.recebido, linha.manual, linha.total), (14, 5, 19))
        self.assertEqual(linha.solicitacoes, (a, b))
        self.assertEqual(linha.referencias, ('NF 1 item 1', 'NF 2 item 1'))
        self.assertEqual(linhas[1].total, 1)
        self.assertEqual(len(Solicitacoes(self.path).list()), 3)

    def test_rejeita_entradas_invalidas_e_duplicadas(self):
        for qtd in ('0', '-1', 'NaN', '1e2', '1,2,3', '0,00001'):
            with self.subTest(qtd=qtd), self.assertRaises(ValueError):
                self.banco.add('123', qtd)
        with self.assertRaises(ValueError):
            self.banco.add('1O23', '1')
        self.assertEqual(self.banco.list(), [])
        compra = CompraConfirmada('123', 5, 'item')
        for compras in ([compra, compra], [compra, CompraConfirmada('456', 5, 'item')],
                        [CompraConfirmada('123', 5, '')]):
            with self.assertRaises(ValueError):
                consolidar(compras, [])
        self.banco.add('123', '1')
        pedidos = self.banco.list()
        with self.assertRaises(ValueError):
            consolidar([], pedidos + pedidos)

    def test_previa_da_janela_atualiza_compras_sem_baixar_pedidos(self):
        import tkinter as tk
        from tkinter import ttk
        from solicitacoes_ui import abrir

        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest('Sessão gráfica indisponível.')
        root.withdraw()
        self.addCleanup(root.destroy)
        self.banco.add('00123', '2')
        confirmadas = [CompraConfirmada('00123', 10, 'NF 1 item 1')]
        janela = abrir(root, lambda: confirmadas, self.banco)
        janela.withdraw()

        def filhos(widget):
            for filho in widget.winfo_children():
                yield filho
                yield from filhos(filho)

        widgets = list(filhos(janela))
        previa = next(i for i in widgets if isinstance(i, ttk.Treeview) and 'total' in i['columns'])
        self.assertEqual(tuple(map(str, previa.item('00123', 'values'))),
                         ('00123', '10', '2', '12'))
        next(i for i in widgets if isinstance(i, ttk.Button) and i['text'] == 'Copiar SKU e quantidade').invoke()
        self.assertEqual(janela.clipboard_get(), '00123\t12')
        confirmadas.clear()
        next(i for i in widgets if isinstance(i, ttk.Button) and i['text'] == 'Atualizar prévia').invoke()
        self.assertEqual(tuple(map(str, previa.item('00123', 'values'))),
                         ('00123', '0', '2', '2'))
        self.assertEqual(len(self.banco.list()), 1)

    def test_lotes_arquivar_restaurar_e_excluir(self):
        id1 = self.banco.add('44946', '1')
        id2 = self.banco.add('47854', '3')
        lote_id = self.banco.arquivar_em_lote([id1, id2], numero_orcamento='1984041', periodo='01/12/2026 a 23/12/2026')
        self.assertIsNotNone(lote_id)
        # Após arquivar, não entra mais nos pendentes
        self.assertEqual(self.banco.list(), [])
        # Mas aparece agrupado nos lotes
        lotes = self.banco.listar_lotes()
        self.assertEqual(len(lotes), 1)
        self.assertEqual(lotes[0].numero_orcamento, '1984041')
        self.assertEqual([i.sku for i in lotes[0].itens], ['44946', '47854'])

        # Restaurar devolve os SKUs para pendentes e remove o lote
        self.banco.restaurar_lote(lote_id)
        self.assertEqual(self.banco.listar_lotes(), [])
        self.assertEqual([i.sku for i in self.banco.list()], ['44946', '47854'])

        # Re-arquivar e excluir definitivamente
        lote_id2 = self.banco.arquivar_em_lote([id1, id2], numero_orcamento='1984042')
        self.banco.excluir_lote(lote_id2)
        self.assertEqual(self.banco.listar_lotes(), [])
        self.assertEqual(self.banco.list(), [])

    def test_migracao_banco_antigo_sem_lote_id(self):
        import sqlite3
        from contextlib import closing
        antigo = Path(self.temp.name) / 'antigo.sqlite3'
        with closing(sqlite3.connect(antigo)) as db, db:
            db.execute('''CREATE TABLE solicitacoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku TEXT NOT NULL,
                quantidade TEXT NOT NULL,
                observacao TEXT NOT NULL,
                data TEXT NOT NULL
            )''')
            db.execute(
                'INSERT INTO solicitacoes (sku, quantidade, observacao, data) VALUES (?, ?, ?, ?)',
                ('54527', '6', '', '2026-12-22'),
            )
        repo = Solicitacoes(antigo)
        pendentes = repo.list()
        self.assertEqual([p.sku for p in pendentes], ['54527'])
        lote_id = repo.arquivar_em_lote([pendentes[0].id], numero_orcamento='123')
        self.assertEqual(repo.list(), [])
        self.assertEqual(len(repo.listar_lotes()), 1)
        self.assertEqual(repo.listar_lotes()[0].id, lote_id)


if __name__ == '__main__':
    unittest.main()
