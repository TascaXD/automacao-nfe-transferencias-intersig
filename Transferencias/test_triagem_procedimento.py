"""Regressões sintéticas do procedimento vigente."""
import unittest
from dataclasses import dataclass
from datetime import date

from triagem import Movimento, selecionar


@dataclass(frozen=True)
class MovimentoComCor(Movimento):
    cor: str = ''


def mov(codigo, tipo='E', cor='roxa'):
    return MovimentoComCor(str(codigo), date(2026, 12, 15), '07',
                           tipo, True, '359', '9605', cor)


class TestProcedimento(unittest.TestCase):
    def test_marco_antes_de_f7_com_entradas_no_mesmo_dia(self):
        chamadas = []
        grade = [mov(8), mov(7, 'S', 'verde'), mov(6), mov(5, 'S', 'verde'), mov(4)]

        def f2(m):
            chamadas.append(('F2', m.codigo))
            return m.codigo, 'Cotação' if m.codigo == '5' else 'Transporte'

        def f7(m):
            chamadas.append(('F7', m.codigo))
            return m.codigo, 'LUCAS SC' if m.codigo == '8' else 'SUSANA'

        marco, linhas = selecionar(grade, f2, f7)
        self.assertEqual(marco.codigo, '5')
        self.assertEqual(chamadas, [('F2', '7'), ('F2', '5'), ('F7', '8'), ('F7', '6')])
        self.assertEqual([linha[2] for linha in linhas], ['CONSULTAR F8'] * 2)

    def test_f2_incompleto_impede_f7(self):
        with self.assertRaisesRegex(ValueError, 'F2 incompleta'):
            selecionar([mov(8), mov(7, 'S', 'verde')], lambda m: (m.codigo, None), self.fail)

    def test_f7_incompleto_fica_pendente(self):
        _, linhas = selecionar([mov(8), mov(7, 'S', 'verde')],
                              lambda m: (m.codigo, 'COTACAO'), lambda m: (m.codigo, None))
        self.assertEqual(linhas[0][2], 'REVISAR')

    @unittest.expectedFailure
    def test_pendente_ignorar_linha_branca(self):
        chamadas = []

        def f7(m):
            chamadas.append(m.codigo)
            return m.codigo, 'SUSANA'

        selecionar([mov(8, cor='branca'), mov(7), mov(6, 'S', 'verde')],
                   lambda m: (m.codigo, 'cotação'), f7)
        self.assertEqual(chamadas, ['7'])

    @unittest.expectedFailure
    def test_pendente_marco_apenas_em_linha_verde(self):
        chamadas = []

        def f2(m):
            chamadas.append(m.codigo)
            return m.codigo, 'cotação'

        marco, _ = selecionar([mov(8, 'S', 'branca'), mov(7), mov(6, 'S', 'verde')],
                             f2, lambda m: (m.codigo, 'SUSANA'))
        self.assertEqual(chamadas, ['6'])
        self.assertEqual(marco.codigo, '6')
