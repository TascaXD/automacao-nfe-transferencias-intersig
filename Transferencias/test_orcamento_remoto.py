from decimal import Decimal
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

import orcamento_remoto as mod
from orcamento_remoto import (
    COORD_CODIGO,
    DriverOrcamento,
    classificar_dialogo,
    eh_tela_orcamentos_venda,
    parse_itens_grade_orcamento,
)


class TestOrcamentoRemoto(unittest.TestCase):
    def test_importa_sem_pyautogui_ou_pytesseract(self):
        self.assertFalse(hasattr(mod, 'pyautogui'))
        self.assertFalse(hasattr(mod, 'pytesseract'))

    def test_classifica_dialogos_conhecidos_e_rejeita_desconhecido_com_sim(self):
        self.assertEqual(
            classificar_dialogo('Cliente associado ao vendedor 144. Deseja alterar?', ['SIM', 'NAO'], 'cliente'),
            ('cliente_vendedor', 'NAO'),
        )
        self.assertEqual(
            classificar_dialogo('Cliente associado ao vendedor 144', ['OK'], 'cliente'),
            ('cliente_vendedor', 'OK'),
        )
        self.assertEqual(
            classificar_dialogo('Deseja recalcular a tributação dos itens?', ['SIM', 'NAO'], 'cliente'),
            ('recalculo_tributacao', 'SIM'),
        )
        self.assertEqual(
            classificar_dialogo('Histórico do cliente: última compra...', ['OK'], 'cliente'),
            ('historico_cliente', 'OK'),
        )
        self.assertEqual(
            classificar_dialogo('Cliente bloqueado para vendas a prazo.', ['OK'], 'cliente'),
            ('cliente_bloqueado', 'OK'),
        )
        self.assertEqual(
            classificar_dialogo('Produto marcado como SOB ENCOMENDA.', ['OK'], 'item'),
            ('sob_encomenda', 'OK'),
        )
        self.assertEqual(
            classificar_dialogo('Atualizar custo pela última entrada?', ['SIM', 'NAO'], 'busca_custo'),
            ('busca_custo', 'SIM'),
        )
        self.assertEqual(
            classificar_dialogo('Alteração de valores unitários Deseja alterar os Valores Unitários dos Produtos ?', ['SIM', 'NAO'], 'busca_custo'),
            ('busca_custo', 'SIM'),
        )
        self.assertIsNone(
            classificar_dialogo('Deseja realmente excluir todo o orçamento?', ['SIM', 'NAO'], 'cliente')
        )

    def test_tratar_dialogos_recusa_dialogo_desconhecido(self):
        app = SimpleNamespace(h=10, pid=777, parar=False)
        driver = DriverOrcamento(app)
        driver.modal = 20
        img_dlg = Image.new('RGB', (380, 140), 'white')
        palavras = [
            {'text': 'Excluir', 'x': 40, 'y': 30, 'width': 60, 'h': 14},
            {'text': 'tudo?', 'x': 110, 'y': 30, 'width': 45, 'h': 14},
            {'text': 'Sim', 'x': 100, 'y': 160, 'width': 35, 'h': 14},
            {'text': 'Não', 'x': 200, 'y': 160, 'width': 35, 'h': 14},
        ]
        cliques = []
        driver._dialogos = lambda: [99]
        driver._clicar = lambda *args, **kwargs: cliques.append((args, kwargs))
        with patch('orcamento_remoto.c.info', return_value=('RAIL_WINDOW', 'Confirmação')), \
             patch('orcamento_remoto.c.rect', return_value=SimpleNamespace(left=0, top=0, right=380, bottom=140)), \
             patch('orcamento_remoto.c.capture', return_value=img_dlg), \
             patch('orcamento_remoto.c.words', return_value=palavras):
            with self.assertRaisesRegex(ValueError, r'Diálogo inesperado no orçamento: Confirmação \(380x140\).*Excluir tudo\?'):
                driver._tratar_dialogos(contexto='cliente')
        self.assertEqual(cliques, [])

    def test_inserir_item_sequencia_completa_com_sob_encomenda(self):
        app = SimpleNamespace(h=10, pid=777, parar=False)
        driver = DriverOrcamento(app, pausa=0.0)
        driver.modal = 20
        eventos = []

        driver._garantir_aba = lambda aba: eventos.append(('aba', aba))
        driver._ativar_janela = lambda w=None: None
        driver._clicar = lambda x, y, w=None, espera=0.35: eventos.append(('clicar', x, y))
        driver._limpar_campo = lambda w=None, repeticoes=12: eventos.append(('limpar', repeticoes))
        driver._tecla = lambda vk, w=None, espera=0.08: eventos.append(('tecla', vk))
        driver._digitar = lambda texto, w=None: eventos.append(('digitar', texto))
        driver._tratar_dialogos = lambda contexto='geral', max_rodadas=8: eventos.append(('dialogos', contexto))
        driver._capturar = lambda w=None: Image.new('RGB', (1096, 726), 'white')

        with patch('orcamento_remoto.ler', return_value='39736'), \
             patch('orcamento_remoto.time.sleep', return_value=None):
            driver._sku_na_grade = lambda img, sku: sku in ('39736',) and ('tecla', 13) in eventos
            driver.inserir_item('39736', Decimal('50'))

        self.assertEqual(eventos, [
            ('aba', 'F5'),
            ('clicar', COORD_CODIGO[0], COORD_CODIGO[1]),
            ('limpar', 12),
            ('digitar', '39736'),
            ('tecla', 13),
            ('dialogos', 'item'),
            ('digitar', '50'),
            ('tecla', 13),
            ('tecla', 13),
            ('tecla', 13),
            ('tecla', 13),
            ('dialogos', 'item'),
        ])

    def test_parse_itens_grade_orcamento(self):
        palavras = [
            {'text': '001', 'x': 20, 'y': 20, 'width': 25, 'h': 12},
            {'text': '39736', 'x': 60, 'y': 20, 'width': 40, 'h': 12},
            {'text': 'FONTE', 'x': 120, 'y': 20, 'width': 45, 'h': 12},
            {'text': '50,00', 'x': 420, 'y': 20, 'width': 40, 'h': 12},
            {'text': 'UN', 'x': 480, 'y': 20, 'width': 20, 'h': 12},
            {'text': '15,50', 'x': 540, 'y': 20, 'width': 40, 'h': 12},
            {'text': '775,00', 'x': 620, 'y': 20, 'width': 50, 'h': 12},
            {'text': '002', 'x': 20, 'y': 60, 'width': 25, 'h': 12},
            {'text': '44946', 'x': 60, 'y': 60, 'width': 40, 'h': 12},
            {'text': 'CABO', 'x': 120, 'y': 60, 'width': 40, 'h': 12},
            {'text': '1', 'x': 420, 'y': 60, 'width': 10, 'h': 12},
        ]
        itens = parse_itens_grade_orcamento(palavras)
        self.assertEqual(itens, [
            {'sku': '39736', 'quantidade': '50,00', 'custo_unitario': '15,50', 'subtotal': '775,00'},
            {'sku': '44946', 'quantidade': '1', 'custo_unitario': None, 'subtotal': None},
        ])

    def test_distingue_orcamentos_compra_de_venda(self):
        self.assertFalse(eh_tela_orcamentos_venda(
            'INTERSIG Vendas (Client/Server) v.25.10.14 - FILIAL SC - [Orçamentos/Pedidos de Compra]'
        ))
        self.assertTrue(eh_tela_orcamentos_venda(
            'INTERSIG Vendas (Client/Server) v.25.10.14 - FILIAL SC - [Orçamentos/Pedidos de Venda]'
        ))
        self.assertTrue(eh_tela_orcamentos_venda(
            'INTERSIG Vendas (Client/Server) v.25.10.14 - FILIAL SC - [Orçamentos/Pedidos]'
        ))

    def test_capturar_nao_exige_foreground_e_ativar_aceita_janela_principal(self):
        app = SimpleNamespace(h=10, pid=777, parar=False)
        driver = DriverOrcamento(app, pausa=0.0)
        driver.modal = 20
        img_fake = Image.new('RGB', (1096, 726), 'white')
        with patch('orcamento_remoto.c.u.IsWindowVisible', return_value=True), \
             patch('orcamento_remoto.c.u.IsIconic', return_value=False), \
             patch('orcamento_remoto.c.pid', return_value=777), \
             patch('orcamento_remoto.c.u.GetForegroundWindow', return_value=999), \
             patch('orcamento_remoto.c.capture', return_value=img_fake):
            self.assertIs(driver._capturar(), img_fake)

        with patch('orcamento_remoto.c.u.IsWindowVisible', return_value=True), \
             patch('orcamento_remoto.c.u.IsIconic', return_value=False), \
             patch('orcamento_remoto.c.pid', return_value=777), \
             patch('orcamento_remoto.c.u.GetForegroundWindow', return_value=10):
            driver._ativar_janela(20)

    def test_ler_resumo_tolera_ocr_total_do_orcamento(self):
        app = SimpleNamespace(h=10, pid=777, parar=False)
        driver = DriverOrcamento(app, pausa=0.0)
        driver.modal = 20
        driver._garantir_aba = lambda aba: None
        driver._capturar = lambda w=None: Image.new('RGB', (1096, 726), 'white')
        with patch('orcamento_remoto.ler', side_effect=[
            '9605 SYMA COMPUTADORES',
            '22/12/2026 16:14',
            'LBV % Total do Or mento 1.234,56',
        ]), patch('orcamento_remoto.c.words', return_value=[]):
            resumo = driver.ler_resumo_tela()
        self.assertEqual(resumo['total_orcamento'], '1.234,56')
        self.assertEqual(resumo['data_hora'], '22/12/2026 16:14')

    def test_selecionar_cliente_nao_redigita_quando_ja_preenchido(self):
        app = SimpleNamespace(h=10, pid=777, parar=False)
        driver = DriverOrcamento(app, pausa=0.0)
        driver.modal = 20
        eventos = []
        driver._tratar_dialogos = lambda contexto='geral', max_rodadas=8: eventos.append(('dialogos', contexto))
        driver._capturar = lambda w=None: Image.new('RGB', (1096, 726), 'white')
        driver._clicar = lambda *a, **kw: eventos.append(('clicar',))
        driver._limpar_campo = lambda *a, **kw: eventos.append(('limpar',))
        driver._digitar = lambda *a, **kw: eventos.append(('digitar',))

        with patch('orcamento_remoto.ler', return_value='9605'):
            driver.selecionar_cliente('9605')

        self.assertEqual(eventos, [('dialogos', 'cliente')])
        self.assertEqual(driver._cliente_lido, '9605')

    def test_sku_na_grade_usa_fallback_invertido_para_linha_azul(self):
        app = SimpleNamespace(h=10, pid=777, parar=False)
        driver = DriverOrcamento(app, pausa=0.0)
        img_fake = Image.new('RGB', (1096, 726), 'white')
        with patch('orcamento_remoto.ler', return_value='005 | 545271 VENTILADOR'), \
             patch('orcamento_remoto.c.words', return_value=[{'text': '54527', 'x': 10, 'y': 10, 'width': 40, 'h': 12}]):
            self.assertTrue(driver._sku_na_grade(img_fake, '54527'))

    def test_ler_itens_grade_corrige_divisoria_no_sku_via_coluna_isolada(self):
        app = SimpleNamespace(h=10, pid=777, parar=False)
        driver = DriverOrcamento(app, pausa=0.0)
        img_fake = Image.new('RGB', (1096, 726), 'white')
        with patch('orcamento_remoto.c.words', side_effect=[
            [],
            [{'text': '004', 'x': 10, 'y': 20, 'width': 20, 'h': 12},
             {'text': '545271', 'x': 50, 'y': 20, 'width': 40, 'h': 12},
             {'text': 'VENTILADOR', 'x': 100, 'y': 20, 'width': 70, 'h': 12},
             {'text': '6,00', 'x': 400, 'y': 20, 'width': 30, 'h': 12},
             {'text': 'UND', 'x': 440, 'y': 20, 'width': 25, 'h': 12},
             {'text': '261,62', 'x': 500, 'y': 20, 'width': 40, 'h': 12},
             {'text': '1.569,72', 'x': 580, 'y': 20, 'width': 50, 'h': 12}],
            [{'text': '54527', 'x': 10, 'y': 20, 'width': 40, 'h': 12}],
            [{'text': '6,00', 'x': 10, 'y': 20, 'width': 30, 'h': 12}],
        ]):
            itens = driver._ler_itens_grade(img_fake)
        self.assertEqual([(i['sku'], i['quantidade']) for i in itens], [('54527', '6,00')])

    def test_inserir_item_pula_quando_sku_ja_esta_na_grade(self):
        app = SimpleNamespace(h=10, pid=777, parar=False)
        driver = DriverOrcamento(app, pausa=0.0)
        driver.modal = 20
        eventos = []
        driver._garantir_aba = lambda aba: eventos.append(('aba', aba))
        driver._capturar = lambda w=None: Image.new('RGB', (1096, 726), 'white')
        driver._sku_na_grade = lambda img, sku: True
        driver._clicar = lambda *a, **kw: eventos.append(('clicar',))
        driver._digitar = lambda *a, **kw: eventos.append(('digitar',))

        driver.inserir_item('54527', Decimal('6'))
        self.assertEqual(eventos, [('aba', 'F5')])

    def test_gravar_orcamento_fecha_modal_e_le_codigo_na_grade(self):
        app = SimpleNamespace(h=10, pid=777, parar=False, tela=lambda: Image.new('RGB', (1301, 769), 'white'))
        driver = DriverOrcamento(app, pausa=0.0)
        driver.modal = 20
        cliques = []
        driver._capturar = lambda w=None: Image.new('RGB', (1096, 726), 'white')
        driver._achar_texto_em_faixa = lambda img, termos, box: (1037, 32)
        driver._clicar = lambda x, y, w=None, espera=0.35: cliques.append((x, y))
        driver._tratar_dialogos = lambda contexto='geral', max_rodadas=8: None
        with patch('orcamento_remoto.c.u.IsWindowVisible', return_value=False), \
             patch('orcamento_remoto.ler', return_value='1984037 22/12/2026'):
            num = driver.gravar_orcamento()
        self.assertEqual(cliques, [(1037, 32)])
        self.assertEqual(num, '1984037')
        self.assertIsNone(driver.modal)

    def test_botoes_dialogo_prioriza_rodape_evitando_texto_no_corpo(self):
        app = SimpleNamespace(h=10, pid=777, parar=False)
        driver = DriverOrcamento(app, pausa=0.0)
        img_dlg = Image.new('RGB', (400, 310), 'white')

        def fake_words(recorte):
            # Na faixa inferior (>= 72% -> height ~87px), só aparece o botão OK.
            if recorte.height < 100:
                return [{'text': 'OK', 'x': 680, 'y': 120, 'width': 30, 'h': 14}]
            return [
                {'text': 'Não', 'x': 120, 'y': 100, 'width': 30, 'h': 14},
                {'text': 'OK', 'x': 680, 'y': 280, 'width': 30, 'h': 14},
            ]

        with patch('orcamento_remoto.c.words', side_effect=fake_words):
            botoes = driver._botoes_dialogo(img_dlg)
        self.assertEqual([nome for nome, _ in botoes], ['OK'])

    def test_tratar_dialogos_aguarda_dialogo_atrasado_apos_cliente(self):
        app = SimpleNamespace(h=10, pid=777, parar=False)
        driver = DriverOrcamento(app, pausa=0.0)
        driver.modal = 20
        img_dlg = Image.new('RGB', (277, 271), 'white')
        palavras = [
            {'text': 'Histórico', 'x': 40, 'y': 30, 'width': 70, 'h': 14},
            {'text': 'do', 'x': 120, 'y': 30, 'width': 20, 'h': 14},
            {'text': 'cliente', 'x': 150, 'y': 30, 'width': 55, 'h': 14},
            {'text': 'OK', 'x': 240, 'y': 140, 'width': 30, 'h': 14},
        ]
        cliques = []
        sequencia_dlgs = iter([[], [], [99], [], [], [], [], []])
        driver._dialogos = lambda: next(sequencia_dlgs, [])
        driver._clicar = lambda *args, **kwargs: cliques.append((args, kwargs))
        with patch('orcamento_remoto.c.info', return_value=('RAIL_WINDOW', 'Cliente')), \
             patch('orcamento_remoto.c.rect', return_value=SimpleNamespace(left=0, top=0, right=277, bottom=271)), \
             patch('orcamento_remoto.c.capture', return_value=img_dlg), \
             patch('orcamento_remoto.c.words', return_value=palavras), \
             patch('orcamento_remoto.time.sleep', return_value=None):
            driver._tratar_dialogos(contexto='cliente', max_rodadas=3)
        self.assertEqual(len(cliques), 1)
        self.assertEqual(cliques[0][1].get('w'), 99)

    def test_ativar_janela_trata_dialogo_pendente_antes_de_falhar(self):
        app = SimpleNamespace(h=10, pid=777, parar=False)
        driver = DriverOrcamento(app, pausa=0.0)
        driver.modal = 20
        driver._contexto_dialogo = 'cliente'
        tratados = []
        fgs = iter([99, 20])
        driver._dialogos = lambda: [99] if not tratados else []

        def fake_tratar(contexto='geral', max_rodadas=8):
            tratados.append((contexto, max_rodadas))

        driver._tratar_dialogos = fake_tratar
        with patch('orcamento_remoto.c.u.IsWindowVisible', return_value=True), \
             patch('orcamento_remoto.c.u.IsIconic', return_value=False), \
             patch('orcamento_remoto.c.pid', return_value=777), \
             patch('orcamento_remoto.c.u.GetForegroundWindow', side_effect=lambda: next(fgs)):
            driver._ativar_janela(20)
        self.assertEqual(tratados, [('cliente', 4)])
