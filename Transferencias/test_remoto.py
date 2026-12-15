import unittest
from unittest.mock import patch

from remoto import Remoto


class TesteGrade(unittest.TestCase):
    def setUp(self):
        self.app = object.__new__(Remoto)
        self.app.tela = lambda: self
        self.crop = lambda box: box
        self.campos = {
            (0,0,820,32): 'Gerenciador de faturamentos',
            (13,129,141,153): '07 / FILIAL SC',
            (996,177,1097,198): '(TODOS)',
            (145,130,235,155): '01/12/2026',
            (280,130,370,155): '15/12/2026',
            (0,549,250,583): 'Limite de Registros 240',
            (360,548,1200,581): 'Qtde: 10 -',
            (960,604,1275,655): 'Código: 123 SAÍDA',
            (15,610,465,635): '359 / TRANSFERENCIA',
        }

    def ler(self):
        with patch('remoto.ler', side_effect=lambda a, box: self.campos[box]):
            return self.app.recorte_f2('01/12/2026','15/12/2026',10,'123')

    def test_grade(self):
        for filtro in ['TODOS', '(TODOS)']:
            self.campos[996,177,1097,198] = filtro
            self.assertEqual(self.ler(), (104,634,1074,699))

    def test_interrupcao(self):
        for box, novo in [((996,177,1097,198),'ENTRADAS'),
                          ((360,548,1200,581),'Qtde: 11 -'),
                          ((960,604,1275,655),'Código: 1234 SAÍDA'),
                          ((145,130,235,155),'02/12/2026'),
                          ((13,129,141,153),'02 / MATRIZ')]:
            with self.subTest(box=box), patch.dict(self.campos, {box: novo}):
                with self.assertRaises(ValueError):
                    self.ler()
