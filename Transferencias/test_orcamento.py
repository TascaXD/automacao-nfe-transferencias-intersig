import unittest
from decimal import Decimal
from unittest.mock import Mock

from orcamento import (
    ROTA_SC_MATRIZ,
    conferir_cabecalho_orcamento,
    conferir_itens_tela,
    montar_plano,
    preparar_orcamento,
)
from solicitacoes import Consolidado


class TestOrcamento(unittest.TestCase):
    def test_montar_plano_preserva_zeros_e_decimais(self):
        dados = [
            Consolidado('00123', Decimal('10'), Decimal('2.5'), ('101/1',), (1,)),
            Consolidado('39736', Decimal('50'), Decimal('0'), ('102/1',), ()),
        ]
        plano = montar_plano(dados, vendedor_atual='LUCAS SC')
        self.assertEqual([i.sku for i in plano.itens], ['00123', '39736'])
        self.assertEqual(plano.total_unidades, Decimal('62.5'))
        self.assertFalse(plano.permitir_gravacao)
        resumo = plano.resumo_conferencia()
        self.assertIn('00123', resumo)
        self.assertIn('12,5', resumo)
        self.assertIn('9605', resumo)
        self.assertIn('42', resumo)

    def test_bloqueios_de_seguranca(self):
        with self.assertRaisesRegex(ValueError, 'Nenhum item'):
            montar_plano([])
        with self.assertRaisesRegex(ValueError, 'confirmação explícita'):
            montar_plano([{'sku': '39736', 'quantidade': '50'}], permitir_gravacao=True)
        with self.assertRaisesRegex(ValueError, 'duplicado'):
            montar_plano([
                {'sku': '00123', 'quantidade': '1'},
                {'sku': '00123', 'quantidade': '2'},
            ])

    def test_conferir_cabecalho(self):
        ok, pend = conferir_cabecalho_orcamento('9605 - MATRIZ', '42 - Cliente Ativo')
        self.assertTrue(ok)
        self.assertEqual(pend, ())
        ok, pend = conferir_cabecalho_orcamento('1000 - OUTRO', '10 - OUTRA')
        self.assertFalse(ok)
        self.assertEqual(len(pend), 2)

    def test_conferir_itens_tela(self):
        plano = montar_plano([{'sku': '39736', 'quantidade': '50'}])
        ok, pend = conferir_itens_tela(plano, [
            {'sku': '39736', 'quantidade': '50', 'custo_unitario': '12,50'},
        ])
        self.assertTrue(ok)
        self.assertEqual(pend, ())

        ok, pend = conferir_itens_tela(plano, [
            {'sku': '39736', 'quantidade': '49', 'custo_unitario': None},
        ])
        self.assertFalse(ok)
        self.assertEqual(len(pend), 2)

    def test_sequencia_preparar_orcamento_e_interrupcao(self):
        driver = Mock()
        driver.ler_vendedor_atual.return_value = 'LUCAS SC'
        driver.ler_resumo_tela.return_value = {
            'cliente': '9605 - MATRIZ',
            'midia': '42 - Cliente Ativo',
            'itens': [{'sku': '39736', 'quantidade': '50', 'custo_unitario': '15,00'}],
        }
        plano = montar_plano([{'sku': '39736', 'quantidade': '50'}])
        resultado = preparar_orcamento(driver, plano)
        self.assertFalse(resultado['gravado'])
        self.assertTrue(resultado['conferido'])
        self.assertEqual(resultado['pendencias'], ())
        self.assertEqual(resultado['vendedor_preservado'], 'LUCAS SC')
        driver.abrir_novo_orcamento.assert_called_once_with(ROTA_SC_MATRIZ.origem_filial)
        driver.selecionar_cliente.assert_called_once_with('9605')
        driver.inserir_item.assert_called_once_with('39736', Decimal('50'))
        driver.garantir_midia.assert_called_once_with('42')
        driver.buscar_custo_ultima_entrada.assert_called_once_with()

        with self.assertRaisesRegex(ValueError, 'interrompida'):
            preparar_orcamento(Mock(), plano, interrompido=lambda: True)


if __name__ == '__main__':
    unittest.main()