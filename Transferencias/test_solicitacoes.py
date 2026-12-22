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


if __name__ == '__main__':
    unittest.main()
