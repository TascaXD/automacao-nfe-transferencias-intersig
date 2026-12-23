import unittest
from unittest.mock import patch

from PIL import Image
from remoto import Remoto, cor_indicativa, faturamento_detalhe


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
        self.campos[13,129,141,153] = '(07 | FILIAL SC'
        self.assertEqual(self.ler(), (104,634,1074,699))

    def test_limite_dinamico_mas_constante(self):
        self.campos[0,549,250,583] = 'Limite de Registros: 500'
        self.assertEqual(self.ler(), (104,634,1074,699))
        self.campos[0,549,250,583] = 'Limite de Registros: 240'
        with self.assertRaisesRegex(ValueError,'Limite da grade alterado'):
            self.ler()

    def test_faturamento_por_celula_isolada_sem_inventar_digitos(self):
        imagem=Image.new('RGB',(1301,769),'white')
        with patch('remoto.ler',side_effect=['FILIAL SC Faturamento:','FILIAL SC Faturamento: OI',
                                               'F000000123','F-000000123','F-OO0000123',
                                               '*000000123','E-000000123','F000000123']):
            self.assertEqual(faturamento_detalhe(imagem),'123')
        with patch('remoto.ler',side_effect=['FILIAL SC Faturamento: F000000124','FILIAL SC Faturamento:',
                                               'F000000123','F-000000123','F-OO0000123',
                                               '*000000123','E-000000123','F000000123']):
            self.assertIsNone(faturamento_detalhe(imagem))

    def test_interrupcao(self):
        for box, novo in [((996,177,1097,198),'ENTRADAS'),
                          ((360,548,1200,581),'Qtde: 11 -'),
                          ((960,604,1275,655),'Código: 1234 SAÍDA'),
                          ((15,610,465,635),'1359 / TRANSFERENCIA'),
                          ((145,130,235,155),'02/12/2026'),
                          ((13,129,141,153),'02 / MATRIZ')]:
            with self.subTest(box=box), patch.dict(self.campos, {box: novo}):
                with self.assertRaises(ValueError):
                    self.ler()

    def test_cor_indicativa(self):
        linha = [{'y': 8, 'h': 12}]
        for rgb, cor in [((220, 255, 220), 'verde'),
                         ((0, 176, 88), 'verde'),
                         ((235, 190, 240), 'roxa'),
                         ((123, 124, 163), 'roxa'),
                         ((255, 255, 255), 'branca'),
                         ((255, 144, 45), 'indefinida')]:
            with self.subTest(cor=cor):
                self.assertEqual(cor_indicativa(Image.new('RGB', (250, 30), rgb), linha), cor)

        imagem = Image.new('RGB', (250, 30), (220, 255, 220))
        imagem.paste((235, 190, 240), (125, 0, 250, 30))
        self.assertEqual(cor_indicativa(imagem, linha), 'indefinida')

        # Grade real: faixa direita branca e centro da linha ocupado por texto.
        imagem = Image.new('RGB', (1301, 30), (123, 124, 163))
        imagem.paste((255, 255, 255), (1120, 0, 1301, 30))
        imagem.paste((0, 0, 0), (0, 5, 900, 11))
        self.assertEqual(cor_indicativa(imagem, linha), 'roxa')

    def test_amostra_grade_e_parcial(self):
        self.app.tela = lambda: Image.new('RGB', (1301, 769), (235, 190, 240))
        self.app.conferir_grade = lambda *args: 10
        self.app.verificar = lambda *args: None
        self.app.h = 1
        palavras = [{'text': '123', 'x': 2, 'y': 8, 'h': 12}]
        with patch('remoto.c.words', return_value=palavras):
            texto, imagem = self.app.amostra_grade('01/12/2026', '15/12/2026', 10)
            self.assertIn('Amostra parcial', texto)
            self.assertIn('[roxa] 123', texto)
            self.assertEqual(imagem.size, (1301, 348))
            with self.assertRaisesRegex(ValueError, 'Quantidade de movimentos mudou'):
                self.app.amostra_grade('01/12/2026', '15/12/2026', 9)

    def test_amostra_aba_recusa_movimento_nao_confirmado(self):
        self.campos.update({(0,0,820,32): 'INTERSIG Vendas - FILIAL SC - Gerenciador de faturamentos',
                            (0,100,570,153): 'Empresa: 07 / FILIAL SC Faturamento: F000000123',
                            (0,210,1260,245): 'Sequência Vendedor Comissão Total'})
        self.app.h = 1
        self.app.verificar = lambda *args: None
        with patch('remoto.ler', side_effect=lambda a, box=None: self.campos.get(box,'Amostra')):
            with self.assertRaisesRegex(ValueError, 'não confirmado'):
                self.app.amostra_aba('01/12/2026', '15/12/2026', 10, '124', 'F7')
            with self.assertRaisesRegex(ValueError, 'não corresponde'):
                self.app.amostra_aba('01/12/2026', '15/12/2026', 10, '123', 'F8')
            texto, _ = self.app.amostra_aba('01/12/2026', '15/12/2026', 10, 'F-000000123', 'F7')
            self.assertIn('Amostra para revisão de F7', texto)
        with self.assertRaisesRegex(ValueError, 'não autorizada'):
            self.app.amostra_aba('01/12/2026', '15/12/2026', 10, '123', 'F9')

    def test_clicar_envia_postmessage_sem_mover_cursor(self):
        from types import SimpleNamespace

        self.app.h = 10
        self.app.tamanho_capturado = (1301, 769)
        self.app.verificar = lambda *args: None
        mensagens = []
        fake_u = SimpleNamespace(
            PostMessageW=lambda h, msg, wp, lp: (mensagens.append((h, msg, wp, lp)), 1)[1],
        )
        rect = SimpleNamespace(left=100, top=50, right=1401, bottom=819)
        with patch('remoto.c.u', fake_u), patch('remoto.c.rect', return_value=rect), \
             patch('remoto.time.sleep', return_value=None):
            self.app.clicar(25, 35)
        lp = (35 << 16) | 25
        self.assertEqual(mensagens, [
            (10, 0x0201, 0x0001, lp),
            (10, 0x0202, 0, lp),
        ])

        with patch('remoto.c.u', fake_u), patch('remoto.c.rect', return_value=rect), \
             patch('remoto.time.sleep', return_value=None):
            with self.assertRaisesRegex(ValueError, 'fora da janela'):
                self.app.clicar(1400, 35)

    def test_verificar_aguarda_janela_transitoria_e_diagnostica_dialogo_persistente(self):
        from types import SimpleNamespace

        self.app.h = 10
        self.app.pid = 777
        self.app.parar = False
        rect_principal = SimpleNamespace(left=0, top=0, right=1301, bottom=769)
        rect_dialogo = SimpleNamespace(left=100, top=100, right=400, bottom=220)
        fake_u = SimpleNamespace(
            IsWindowVisible=lambda h: True,
            IsIconic=lambda h: False,
        )

        def fake_info(h):
            return ('RAIL_WINDOW', 'INTERSIG Vendas (Client/Server)') if h == 10 else ('RAIL_WINDOW', 'Aviso do sistema')

        def fake_rect(h):
            return rect_principal if h == 10 else rect_dialogo

        sequencia_outras = [[99], []]
        self.app.outras = lambda: sequencia_outras.pop(0) if sequencia_outras else []
        with patch('remoto.c.u', fake_u), patch('remoto.c.pid', return_value=777), \
             patch('remoto.c.info', side_effect=fake_info), patch('remoto.c.rect', side_effect=fake_rect), \
             patch('remoto.time.sleep', return_value=None):
            self.app.verificar(self.app.h)

        self.app.outras = lambda: [99]
        with patch('remoto.c.u', fake_u), patch('remoto.c.pid', return_value=777), \
             patch('remoto.c.info', side_effect=fake_info), patch('remoto.c.rect', side_effect=fake_rect), \
             patch('remoto.time.sleep', return_value=None):
            with self.assertRaisesRegex(ValueError, r'Sessão mudou ou há diálogo aberto: Aviso do sistema \(300x120\)\.'):
                self.app.verificar(self.app.h)
