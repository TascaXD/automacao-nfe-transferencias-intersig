from decimal import Decimal
import unittest
from unittest.mock import patch

from detalhes import ler_compra, ler_f4, ler_f8


class Imagem:
    size = (1301, 769)

    def __init__(self, caixa=None):
        self.caixa = caixa

    def crop(self, caixa):
        return Imagem((self.caixa, caixa) if self.caixa else caixa)


def palavra(texto, x=1, y=1, largura=8):
    return dict(text=texto, x=x*2, y=y*2, width=largura*2, h=18)


class TesteDetalhes(unittest.TestCase):
    def setUp(self):
        self.dados = {
            (0, 0, 820, 32): [palavra('INTERSIG Vendas - FILIAL SC - Gerenciador de faturamentos')],
            (0, 100, 570, 153): [palavra('Empresa: 07 / FILIAL SC Faturamento: F000001234')],
            (0, 100, 1260, 209): [palavra('Fornecedor: EXEMPLO LTDA')],
            (0, 605, 1300, 700): [palavra('Qtde: 2 -')],
        }
        self.mock = patch('detalhes.c.words', side_effect=lambda img: self.dados.get(img.caixa, []))
        self.mock.start()
        self.addCleanup(self.mock.stop)

    def f4(self):
        self.dados[0,210,1260,245] = [palavra('Item Código Descrição Quantidade')]
        self.dados[0,235,1260,605] = [
            palavra('1', 30, 10), palavra('00042', 92, 10), palavra('1.234,50', 500, 10),
            palavra('2', 30, 32), palavra('00042', 92, 32), palavra('2', 500, 32),
        ]

    def test_f4_preserva_zero_e_separacao_por_item(self):
        self.f4()
        leitura = ler_f4(Imagem(), '1234')
        self.assertTrue(leitura.completo)
        self.assertEqual(leitura.total, 2)
        self.assertEqual(leitura.fornecedor, 'EXEMPLO LTDA')
        self.assertEqual([i.sku for i in leitura.itens], ['00042','00042'])
        self.assertEqual([i.quantidade for i in leitura.itens], [Decimal('1234.50'), Decimal('2')])
        self.assertNotEqual(leitura.itens[0].referencia, leitura.itens[1].referencia)

    def test_f4_cobertura_e_identidade(self):
        self.f4()
        self.dados[0,605,1300,700] = [palavra('Total 150,00')]
        amostra = ler_f4(Imagem(), '1234')
        self.assertFalse(amostra.completo)
        self.assertEqual(len(amostra.itens), 2)
        self.assertTrue(ler_f4(Imagem(), '1234', total_esperado=2).completo)
        self.assertFalse(ler_f4(Imagem(), '1234', total_esperado=3).completo)
        self.assertFalse(ler_f4(Imagem(), '9876').itens)
        self.dados[0,235,1260,605][3] = palavra('3', 30, 32)
        self.assertFalse(ler_f4(Imagem(), '1234', total_esperado=2).completo)

    def test_f8_multiplos_e_duplicidade(self):
        self.dados[0,210,1260,245] = [palavra('Código Data Pedido')]
        self.dados[0,235,1260,605] = [
            palavra('001234', 30, 10), palavra('21/12/2026', 185, 10),
            palavra('004321', 30, 32), palavra('21/12/2026', 185, 32),
        ]
        resultado = ler_f8(Imagem(), 'F-000001234')
        self.assertTrue(resultado.completo)
        self.assertEqual(resultado.pedidos, ('001234','004321'))
        self.dados[0,235,1260,605][2] = palavra('001234', 30, 32)
        self.assertFalse(ler_f8(Imagem(), '1234').completo)

    def test_f4_quantidade_separada_exige_virgula_no_recorte(self):
        self.f4()
        self.dados[0,235,1260,605][2] = palavra('1', 518, 10)
        self.dados[0,235,1260,605].insert(3,palavra('0000',530,10))
        leitura=ler_f4(Imagem(),'1234')
        self.assertFalse(leitura.completo)
        self.assertEqual(leitura.itens[0].sku,'00042')
        self.assertIsNone(leitura.itens[0].quantidade)
        self.dados[500,239,560,259] = [palavra('1,0000')]
        leitura=ler_f4(Imagem(),'1234')
        self.assertTrue(leitura.completo)
        self.assertEqual(leitura.itens[0].quantidade,Decimal('1.0000'))

    def test_f4_valor_monetario_exige_virgula(self):
        self.f4()
        self.dados[0,235,1260,605].append(palavra('298300', 580, 10))
        self.dados[0,235,1260,605].append(palavra('1.491,50', 670, 10))
        leitura = ler_f4(Imagem(), '1234')
        self.assertIsNone(leitura.itens[0].valor_unitario)
        self.assertEqual(leitura.itens[0].total, Decimal('1491.50'))

    def test_compra_confere_colunas_e_as_duas_observacoes(self):
        self.dados[0,0,820,32] = [palavra('INTERSIG Vendas - FILIAL SC - Pedidos de Compra')]
        self.dados[1100,614,1287,638] = [palavra('Qtde: 1 -')]
        self.dados[0,245,1280,277] = [palavra('Código',20), palavra('Empresa',100), palavra('Fornecedor',200), palavra('Data',450)]
        self.dados[0,277,1280,330] = [palavra('001234',20), palavra('07',100), palavra('EXEMPLO LTDA',200)]
        obs = (385,638,1280,723)
        for caixa in ((0,3,115,42),(0,43,115,80)):
            self.dados[obs,caixa] = [palavra('Observação:')]
        self.dados[obs,(115,3,890,42)] = [palavra('Enviar à Matriz')]
        self.dados[obs,(115,43,890,80)] = [palavra('Conferência')]
        leitura = ler_compra(Imagem(), '001234', fornecedor_esperado='Exemplo Ltda')
        self.assertTrue(leitura.completo, leitura.pendencias)
        self.assertEqual(leitura.observacoes, ('Enviar à Matriz','Conferência'))
        self.assertFalse(ler_compra(Imagem(), '001234', fornecedor_esperado='Outros').completo)
        self.dados[obs,(115,43,890,80)] = []
        self.assertTrue(ler_compra(Imagem(), '001234', fornecedor_esperado='Exemplo Ltda').completo)


if __name__ == '__main__':
    unittest.main()
