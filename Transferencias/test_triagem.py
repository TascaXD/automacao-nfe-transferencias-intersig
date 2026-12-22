import unittest
from datetime import date
from dataclasses import replace
from triagem import Movimento, selecionar


def mov(i, tipo='E'):
    return Movimento(str(i), date(2026, 1, 2), '07', tipo, True, '357' if tipo == 'E' else '359', '9605',
                     'roxa' if tipo == 'E' else 'verde')


class Teste(unittest.TestCase):
    def test_ordem(self):
        chamadas = []

        def obs(m):
            chamadas.append('F2-' + m.codigo)
            return m.codigo, {'6': '', '2': 'Valor Cotação R$'}[m.codigo]

        def vendedor(m):
            chamadas.append('F7-' + m.codigo)
            return m.codigo, {'7': ' lucas  sc ', '5': 'SUSANA', '4': 'Lucas', '3': None}[m.codigo]

        grade = [replace(mov(10, 'S'), valido=False), replace(mov(9, 'S'), cliente='1'),
                 replace(mov(8, 'S'), transacao='442'), mov(7), mov(6, 'S'), mov(5),
                 mov(4), mov(3), mov(2, 'S'), mov(1)]
        marco, linhas = selecionar(grade, obs, vendedor)
        self.assertEqual(marco.codigo, '2')
        self.assertEqual(chamadas, ['F2-6', 'F2-2', 'F7-7', 'F7-5', 'F7-4', 'F7-3'])
        self.assertEqual([r[2] for r in linhas],
                         ['CONSULTAR F8', 'CONSULTAR F8', 'CONSULTAR F8', 'REVISAR'])

    def test_bloqueios(self):
        e, s = mov(2), mov(1, 'S')
        for grade in [[e], [e, e, s], [replace(e, filial='02'), s],
                      [replace(e, valido=None), s], [replace(e, dia=date.min), s],
                      [e, replace(s, cliente='')]]:
            with self.subTest(grade=grade), self.assertRaises(ValueError):
                selecionar(grade, lambda m: (m.codigo, 'cotacao'), self.fail)

    def test_f2(self):
        for leitura in [('2', None), ('3', 'cotação')]:
            with self.assertRaises(ValueError):
                selecionar([mov(2, 'S'), mov(1, 'S')], lambda m: leitura, self.fail)

    def test_f7(self):
        with self.assertRaisesRegex(ValueError, 'F7'):
            selecionar([mov(2), mov(1, 'S')], lambda m: ('1', 'COTACAO'),
                       lambda m: ('1', 'SUSANA'))
