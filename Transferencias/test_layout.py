import unittest
from unittest.mock import patch

from PIL import Image

from layout import Layout
from remoto import Remoto
from varredura import linha_ativa
from detalhes import ler_f4, ler_f8


class TesteLayout(unittest.TestCase):
    def imagem(self, tamanho, topo, baixo, esquerda, direita):
        im = Image.new('RGB', tamanho, 'white')
        im.paste((0, 196, 98), (esquerda, topo, direita + 1, topo + 5))
        im.paste((0, 196, 98), (esquerda, baixo, direita + 1, baixo + 20))
        return im

    def test_moldura_restaurada_e_maximizada(self):
        casos = [((1301, 769), 57, 728, 7, 1280, 240, 15),
                 ((1366, 720), 49, 687, 7, 1359, 232, 14),
                 ((1500, 900), 57, 859, 7, 1479, 240, 21)]
        for tamanho, topo, baixo, esquerda, direita, primeira, n in casos:
            with self.subTest(tamanho=tamanho):
                im = self.imagem(tamanho, topo, baixo, esquerda, direita)
                l = Layout.de(im)
                self.assertEqual(l.topo(240), primeira)
                self.assertEqual(l.baixo(714), baixo - 14)
                self.assertEqual(l.direita(1280), direita)
                self.assertEqual(len(l.linhas_grade), n)
                y = l.linhas_grade[-1]
                im.paste((0, 0, 0), (33, y + 5, 130, y + 6))
                self.assertEqual(linha_ativa(im), y)

    def test_filtros_maximizados_mantem_validacao_exata(self):
        im = self.imagem((1366, 720), 49, 687, 7, 1359)
        l = Layout.de(im)
        campos = {
            (0, 0, 820, 32): 'Gerenciador de faturamentos',
            l.caixa((13, 129, 141, 153)): '07 / FILIAL SC',
            l.caixa((145, 130, 235, 155)): '01/12/2026',
            l.caixa((280, 130, 370, 155)): '22/12/2026',
            l.caixa((996, 177, 1097, 198), horizontal='direita'): '(TODOS)',
            l.caixa((60, 557, 250, 580), vertical='baixo'): 'Limite de Registros: 240',
            l.caixa((360, 548, 1200, 581), horizontal='estender', vertical='baixo'): 'Qtde: 82 -',
        }
        app = object.__new__(Remoto)
        with patch('remoto.ler', side_effect=lambda _, box: campos.get(box, '')):
            self.assertEqual(app.conferir_grade(im, '01/12/2026', '22/12/2026'), 82)
            campos[l.caixa((996, 177, 1097, 198), horizontal='direita')] = 'ENTRADAS'
            with self.assertRaises(ValueError):
                app.conferir_grade(im, '01/12/2026', '22/12/2026')

    def test_detalhes_redimensionados_exigem_cobertura(self):
        class Imagem:
            size = (1366, 720)

            def crop(self, caixa):
                return caixa

        def palavra(texto, x=1):
            return dict(text=texto, x=x*2, y=10, width=10, h=18)

        im = Imagem()
        l = Layout.de(im)
        cabecalho = l.caixa((0, 210, 1260, 245), horizontal='estender')
        grade = l.caixa((0, 235, 1260, 605), horizontal='estender', vertical='estender')
        contador = l.caixa((0, 605, 1300, 700), horizontal='estender', vertical='baixo')
        textos = {(0, 0, 820, 32): [palavra('GERENCIADOR DE FATURAMENTOS FILIAL SC')],
                  contador: [palavra('Qtde: 1 -')],
                  cabecalho: [palavra('Item Código Descrição Quantidade')],
                  grade: [palavra('1', 30), palavra('00042', 100), palavra('2', 510)]}
        with patch('detalhes.faturamento_detalhe', return_value='123'), \
             patch('detalhes.c.words', side_effect=lambda caixa: textos.get(caixa, [])):
            self.assertTrue(ler_f4(im, '123').completo)
            textos[cabecalho] = [palavra('Código Data Pedido')]
            textos[grade] = [palavra('1234', 30), palavra('22/12/2026', 185)]
            self.assertTrue(ler_f8(im, '123').completo)
            textos[contador] = [palavra('Qtde: 2 -')]
            self.assertFalse(ler_f8(im, '123').completo)
