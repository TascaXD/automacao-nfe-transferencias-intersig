from datetime import datetime
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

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
            banco.add('00123', '3,5')
            plano = montar_plano(consolidar(compras, banco.list()))

        por_sku = {i.sku: i for i in plano.itens}
        self.assertTrue(por_sku['39736'].verificar_custo)
        self.assertEqual(por_sku['39736'].custo_esperado, Decimal('15.50'))
        self.assertEqual(por_sku['39736'].quantidade, Decimal('50'))
        self.assertFalse(por_sku['00123'].verificar_custo)
        self.assertIsNone(por_sku['00123'].custo_esperado)

    def test_grava_quando_total_das_nfs_e_custos_batem_com_intersig(self):
        compras = [
            CompraConfirmada('39736', Decimal('50'), '101/1', Decimal('15.00')),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            banco = Solicitacoes(Path(tmp) / 'extras.sqlite3')
            banco.add('00123', '2')
            plano = montar_plano(
                consolidar(compras, banco.list()),
                total_nfs_esperado='750,00',
                data_hora_minima=datetime(2026, 7, 10, 10, 0),
            )

        driver = Mock()
        driver.ler_vendedor_atual.return_value = 'LUCAS SC'
        driver.ler_resumo_tela.return_value = {
            'cliente': '9605 - MATRIZ',
            'midia': '42 - Cliente Ativo',
            'data_hora': '10/07/2026 10:57',
            'total_orcamento': '950,00',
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

    def test_bloqueia_gravacao_se_data_anterior_ou_total_divergente(self):
        compras = [CompraConfirmada('39736', Decimal('50'), '101/1', Decimal('15.00'))]
        plano = montar_plano(
            consolidar(compras, []),
            total_nfs_esperado='9.618,59',
            data_hora_minima=datetime(2026, 7, 10, 11, 0),
        )
        driver = Mock()
        driver.ler_vendedor_atual.return_value = 'LUCAS SC'
        driver.ler_resumo_tela.return_value = {
            'cliente': '9605 - MATRIZ',
            'midia': '42 - Cliente Ativo',
            'data_hora': '10/07/2026 10:50',
            'total_orcamento': '14.829,56',
            'itens': [
                {'sku': '39736', 'quantidade': '50', 'custo_unitario': '15,00', 'subtotal': '750,00'},
            ],
        }

        res = gerar_orcamento(driver, plano)
        self.assertFalse(res['conferido'])
        self.assertFalse(res['gravado'])
        self.assertTrue(any('anterior' in p for p in res['pendencias']))
        self.assertTrue(any('diverge da soma das NFs' in p for p in res['pendencias']))
        driver.gravar_orcamento.assert_not_called()

    def test_tolera_arredondamento_subtotal_exibicao_duas_casas(self):
        compras = [CompraConfirmada('39736', Decimal('50'), '101/1', Decimal('32.74'))]
        plano = montar_plano(consolidar(compras, []))
        driver = Mock()
        driver.ler_vendedor_atual.return_value = 'LUCAS SC'
        driver.ler_resumo_tela.return_value = {
            'cliente': '9605 - MATRIZ',
            'midia': '42 CLIENTE ATIVO',
            'data_hora': '22/12/2026 16:56',
            'total_orcamento': '1.636,92',
            'itens': [
                {'sku': '39736', 'quantidade': '50,00', 'custo_unitario': '32,74', 'subtotal': '1.636,92'},
            ],
        }
        res = gerar_orcamento(driver, plano, gravar=False)
        self.assertTrue(res['conferido'])
        self.assertEqual(res['pendencias'], ())

    def test_fluxo_completo_nf_mais_sku_extra_grava_orcamento(self):
        with tempfile.TemporaryDirectory() as tmp:
            banco = Solicitacoes(Path(tmp) / 'extras.sqlite3')
            banco.add('00123', '4')

            busca = Busca(
                compras=(CompraConfirmada('39736', Decimal('50'), '101/1', Decimal('22.40')),),
                relatorio='NF 1702188 confirmada',
                resumo='1 entrada(s) verificadas | 0 com pendências | 1 item(ns) confirmados',
                total_nfs_esperado=Decimal('1120.00'),
            )
            driver = Mock()
            driver.ler_vendedor_atual.return_value = 'LUCAS SC'
            driver.ler_resumo_tela.return_value = {
                'cliente': '9605 - MATRIZ',
                'midia': '42 - Cliente Ativo',
                'data_hora': '22/12/2026 10:40',
                'total_orcamento': '1.120,00',
                'itens': [
                    {'sku': '00123', 'quantidade': '4', 'custo_unitario': None},
                    {'sku': '39736', 'quantidade': '50', 'custo_unitario': '22,40', 'subtotal': '1120,00'},
                ],
            }
            driver.gravar_orcamento.return_value = '55443'

            with patch('fluxo_transferencia.CHECKPOINT_PATH', Path(tmp) / 'checkpoint.json'):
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

    def test_bloqueia_gravacao_sem_total_da_nf_de_compra(self):
        compras = [CompraConfirmada('39736', Decimal('50'), '101/1', Decimal('29.83'))]
        plano = montar_plano(consolidar(compras, []))
        driver = Mock()
        driver.ler_vendedor_atual.return_value = 'LUCAS SC'
        driver.ler_resumo_tela.return_value = {
            'cliente': '9605 - MATRIZ',
            'midia': '42 CLIENTE ATIVO',
            'data_hora': '22/12/2026 16:56',
            'total_orcamento': '1.636,92',
            'itens': [
                {'sku': '39736', 'quantidade': '50,00', 'custo_unitario': '32,74', 'subtotal': '1.636,92'},
            ],
        }
        res = gerar_orcamento(driver, plano, gravar=True)
        self.assertFalse(res['conferido'])
        self.assertFalse(res['gravado'])
        self.assertTrue(any('Total esperado da(s) NF(s)' in p for p in res['pendencias']))
        driver.gravar_orcamento.assert_not_called()

    def test_aprova_quando_total_nf_bate_mesmo_com_custo_f4_diferente(self):
        compras = [CompraConfirmada('39736', Decimal('50'), '101/1', Decimal('29.83'))]
        plano = montar_plano(consolidar(compras, []), total_nfs_esperado=Decimal('1636.92'))
        driver = Mock()
        driver.ler_vendedor_atual.return_value = 'LUCAS SC'
        driver.ler_resumo_tela.return_value = {
            'cliente': '9605 - MATRIZ',
            'midia': '42 CLIENTE ATIVO',
            'data_hora': '22/12/2026 16:56',
            'total_orcamento': '1.636,92',
            'itens': [
                {'sku': '39736', 'quantidade': '50,00', 'custo_unitario': '32,74', 'subtotal': '1.636,92'},
            ],
        }
        res = gerar_orcamento(driver, plano, gravar=False)
        self.assertTrue(res['conferido'])
        self.assertEqual(res['pendencias'], ())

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