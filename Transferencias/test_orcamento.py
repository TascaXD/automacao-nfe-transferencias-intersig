import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

from busca_automatica import Busca
from fluxo_transferencia import executar_transferencia
from orcamento import ROTA_SC_MATRIZ, gerar_orcamento, montar_plano
from solicitacoes import CompraConfirmada, Solicitacoes, consolidar


class TestOrcamento(unittest.TestCase):
    def test_plano_usa_custo_da_nf_mais_recente_e_marca_manual_sem_checagem_custo(self):
        compras = [
            CompraConfirmada('39736', Decimal('20'), '101/1', Decimal('14.00')),
            CompraConfirmada('39736', Decimal('30'), '102/1', Decimal('15.50')),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            banco = Solicitacoes(Path(tmp) / 'extras.sqlite3')
            banco.add('00123', '3,5', 'Extra chat')
            plano = montar_plano(consolidar(compras, banco.list()))

        por_sku = {i.sku: i for i in plano.itens}
        self.assertTrue(por_sku['39736'].verificar_custo)
        self.assertEqual(por_sku['39736'].custo_esperado, Decimal('15.50'))
        self.assertEqual(por_sku['39736'].quantidade, Decimal('50'))
        self.assertFalse(por_sku['00123'].verificar_custo)
        self.assertIsNone(por_sku['00123'].custo_esperado)

    def test_grava_quando_custo_intersig_bate_com_nf_e_ignora_custo_de_manual(self):
        compras = [CompraConfirmada('39736', Decimal('50'), '101/1', Decimal('15.00'))]
        with tempfile.TemporaryDirectory() as tmp:
            banco = Solicitacoes(Path(tmp) / 'extras.sqlite3')
            banco.add('00123', '2', 'Manual')
            plano = montar_plano(consolidar(compras, banco.list()))

        driver = Mock()
        driver.ler_vendedor_atual.return_value = 'LUCAS SC'
        driver.ler_resumo_tela.return_value = {
            'cliente': '9605 - MATRIZ',
            'midia': '42 - Cliente Ativo',
            'itens': [
                {'sku': '39736', 'quantidade': '50', 'custo_unitario': '15,00', 'subtotal': '750,00'},
                {'sku': '00123', 'quantidade': '2', 'custo_unitario': None},
            ],
        }
        driver.gravar_orcamento.return_value = '98765'

        res = gerar_orcamento(driver, plano)
        self.assertTrue(res['conferido'])
        self.assertTrue(res['gravado'])
        self.assertEqual(res['numero'], '98765')
        driver.buscar_custo_ultima_entrada.assert_called_once_with()
        driver.gravar_orcamento.assert_called_once_with()

    def test_bloqueia_gravacao_se_custo_intersig_divergir_da_nf_ou_subtotal_errado(self):
        compras = [CompraConfirmada('39736', Decimal('50'), '101/1', Decimal('15.00'))]
        plano = montar_plano(consolidar(compras, []))
        driver = Mock()
        driver.ler_vendedor_atual.return_value = 'LUCAS SC'
        driver.ler_resumo_tela.return_value = {
            'cliente': '9605 - MATRIZ',
            'midia': '42 - Cliente Ativo',
            'itens': [
                {'sku': '39736', 'quantidade': '50', 'custo_unitario': '18,90', 'subtotal': '700,00'},
            ],
        }

        res = gerar_orcamento(driver, plano)
        self.assertFalse(res['conferido'])
        self.assertFalse(res['gravado'])
        self.assertEqual(len(res['pendencias']), 2)
        self.assertIn('custo incoerente', res['pendencias'][0])
        self.assertIn('subtotal incoerente', res['pendencias'][1])
        driver.gravar_orcamento.assert_not_called()

    def test_fluxo_completo_nf_mais_sku_extra_grava_orcamento(self):
        with tempfile.TemporaryDirectory() as tmp:
            banco = Solicitacoes(Path(tmp) / 'extras.sqlite3')
            banco.add('00123', '4', 'Pedido no chat')

            busca = Busca(
                compras=(CompraConfirmada('39736', Decimal('50'), '101/1', Decimal('22.40')),),
                relatorio='NF 1702188 confirmada',
                resumo='1 entrada(s) verificadas | 0 com pendências | 1 item(ns) confirmados',
            )
            driver = Mock()
            driver.ler_vendedor_atual.return_value = 'LUCAS SC'
            driver.ler_resumo_tela.return_value = {
                'cliente': '9605 - MATRIZ',
                'midia': '42 - Cliente Ativo',
                'itens': [
                    {'sku': '00123', 'quantidade': '4', 'custo_unitario': None},
                    {'sku': '39736', 'quantidade': '50', 'custo_unitario': '22,40', 'subtotal': '1120,00'},
                ],
            }
            driver.gravar_orcamento.return_value = '55443'

            res = executar_transferencia(
                Mock(),
                '01/12/2026',
                '22/12/2026',
                banco=banco,
                driver_orcamento=driver,
                executar_busca=lambda *a, **kw: busca,
            )
            self.assertTrue(res.sucesso)
            self.assertEqual(res.numero_orcamento, '55443')
            driver.abrir_novo_orcamento.assert_called_once_with(ROTA_SC_MATRIZ.origem_filial)
            driver.buscar_custo_ultima_entrada.assert_called_once_with()
            driver.gravar_orcamento.assert_called_once_with()

    def test_fluxo_para_se_etapa1_parcial(self):
        busca = Busca(
            compras=(),
            relatorio='Marco ausente',
            resumo='0 entrada(s) | Resultado parcial: revisão necessária.',
        )
        driver = Mock()
        res = executar_transferencia(
            Mock(),
            '01/12/2026',
            '22/12/2026',
            banco=Mock(list=lambda: []),
            driver_orcamento=driver,
            executar_busca=lambda *a, **kw: busca,
        )
        self.assertFalse(res.sucesso)
        self.assertEqual(res.etapa, 'IDENTIFICACAO')
        driver.abrir_novo_orcamento.assert_not_called()


if __name__ == '__main__':
    unittest.main()