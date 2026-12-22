"""Regressões sintéticas do procedimento vigente."""
import unittest
from dataclasses import replace
from datetime import date

from triagem import Movimento, selecionar


def mov(codigo, tipo='E', cor='roxa'):
    return Movimento(str(codigo), date(2026, 12, 15), '07',
                     tipo, True, '357' if tipo == 'E' else '359', '9605', cor)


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

    def test_linha_branca_ignorada_em_f7(self):
        chamadas = []

        def f7(m):
            chamadas.append(m.codigo)
            return m.codigo, 'SUSANA'

        marco, linhas = selecionar([mov(8, cor='branca'), mov(7), mov(6, 'S', 'verde')],
                   lambda m: (m.codigo, 'cotação'), f7)
        self.assertEqual(marco.codigo, '6')
        self.assertEqual(chamadas, ['7'])
        self.assertEqual([linha[0].codigo for linha in linhas], ['7'])
        self.assertEqual([linha[2] for linha in linhas], ['CONSULTAR F8'])

    def test_linha_branca_ignorada_em_f2(self):
        chamadas = []

        def f2(m):
            chamadas.append(m.codigo)
            return m.codigo, 'cotação'

        marco, linhas = selecionar([mov(8, 'S', 'branca'), mov(7), mov(6, 'S', 'verde')],
                             f2, lambda m: (m.codigo, 'SUSANA'))
        self.assertEqual(chamadas, ['6'])
        self.assertEqual(marco.codigo, '6')
        self.assertEqual([linha[0].codigo for linha in linhas], ['7'])

    def test_cor_ausente_ou_incompativel_bloqueia(self):
        for entrada in (mov(8, cor=''), mov(8, cor='verde')):
            with self.subTest(entrada=entrada), self.assertRaisesRegex(ValueError, '[Cc]or'):
                selecionar([entrada, mov(6, 'S', 'verde')], self.fail, self.fail)

    def test_marco_excepcional_confirmado_e_valido_somente_nesta_consulta(self):
        grade = [mov(8), mov(7, 'S', 'verde'), mov(6), mov(5, 'S', 'verde')]
        marco, linhas = selecionar(grade, self.fail, lambda m: (m.codigo, 'SUSANA'),
                                   marco_confirmado='5')
        self.assertEqual(marco.codigo, '5')
        self.assertEqual([linha[0].codigo for linha in linhas], ['8', '6'])
        marco, _ = selecionar(grade, lambda m: (m.codigo, 'cotação'), lambda m: (m.codigo, 'SUSANA'))
        self.assertEqual(marco.codigo, '7')

    def test_marco_excepcional_invalido_bloqueia(self):
        for saida in (mov(7, 'S', 'branca'), replace(mov(7, 'S', 'verde'), cliente='9999'),
                      replace(mov(7, 'S', 'verde'), valido=False), mov(7)):
            with self.subTest(saida=saida), self.assertRaisesRegex(ValueError, '[Mm]arco'):
                selecionar([mov(8), saida, mov(6, 'S', 'verde')], self.fail, self.fail,
                           marco_confirmado='7')
        with self.assertRaisesRegex(ValueError, 'não encontrado'):
            selecionar([mov(8), mov(7, 'S', 'verde')], self.fail, self.fail, marco_confirmado='6')

    def test_nome_completo_lucas_e_outro_responsavel(self):
        grade = [mov(8), mov(7), mov(6, 'S', 'verde')]
        f2 = lambda m: (m.codigo, 'Cotação')
        f7 = lambda m: (m.codigo, {'8': 'Lucas Exemplo', '7': 'Outro vendedor'}[m.codigo])
        _, linhas = selecionar(grade, f2, f7)
        self.assertEqual([linha[2] for linha in linhas], ['CONSULTAR F8', 'OUTRO RESPONSÁVEL'])
        _, linhas = selecionar(grade, f2, f7, vendedores_confirmados=('Lucas Exemplo',))
        self.assertEqual([linha[2] for linha in linhas], ['CONSULTAR F8', 'OUTRO RESPONSÁVEL'])
