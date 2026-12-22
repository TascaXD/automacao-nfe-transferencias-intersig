"""Driver de tela para Venda → Orçamentos/Pedidos de Venda no INTERSIG (via OCR/texto)."""
from __future__ import annotations

import re
import time
from decimal import Decimal

import pyautogui
from PIL import ImageGrab
import pytesseract
from pytesseract import Output

from solicitacoes import formatar


ROTULOS = {
    'menu_venda': ('Venda',),
    'item_orcamentos': ('Orçamentos/Pedidos de Venda', 'Orcamentos/Pedidos de Venda', 'Orçamentos'),
    'btn_novo': ('Novo',),
    'campo_cliente': ('Cliente',),
    'campo_vendedor': ('Vendedor',),
    'campo_codigo': ('Código', 'Codigo'),
    'campo_quantidade': ('Quantidade',),
    'btn_busca_custo': ('Busca custo da última entrada', 'Busca custo da ultima entrada', 'Busca custo'),
    'campo_midia': ('Mídia', 'Midia'),
    'btn_gravar': ('Gravar',),
    'btn_sim': ('Sim',),
}


class DriverOrcamento:
    """Executa os passos da Etapa 2 localizando elementos pelo texto visível na tela."""

    def __init__(self, app=None, *, pausa: float = 0.25, timeout: float = 8.0):
        self.app = app
        self.pausa = pausa
        self.timeout = timeout
        self._vendedor_lido = ''
        self._midia_preenchida = ''
        self._cliente_preenchido = ''

    def _checar_parada(self):
        if self.app is not None and getattr(self.app, 'parar', False):
            raise ValueError('Execução interrompida pelo operador.')

    def _esperar(self, segundos: float | None = None):
        time.sleep(self.pausa if segundos is None else segundos)

    def _capturar_tela(self):
        self._checar_parada()
        if self.app is not None and hasattr(self.app, 'capturar'):
            return self.app.capturar()
        return ImageGrab.grab()

    def _ocr_palavras(self, imagem=None):
        img = self._capturar_tela() if imagem is None else imagem
        dados = pytesseract.image_to_data(img, lang='por', output_type=Output.DICT)
        palavras = []
        for i in range(len(dados['text'])):
            txt = (dados['text'][i] or '').strip()
            if not txt:
                continue
            palavras.append({
                'text': txt,
                'left': dados['left'][i],
                'top': dados['top'][i],
                'width': dados['width'][i],
                'height': dados['height'][i],
                'line_num': (dados['block_num'][i], dados['par_num'][i], dados['line_num'][i]),
            })
        return palavras, img

    def _encontrar_texto(self, termos: tuple[str, ...], *, timeout: float | None = None):
        limite = time.monotonic() + (self.timeout if timeout is None else timeout)
        termos_norm = [t.lower() for t in termos]
        while True:
            self._checar_parada()
            palavras, _ = self._ocr_palavras()
            linhas = {}
            for p in palavras:
                linhas.setdefault(p['line_num'], []).append(p)
            for itens in linhas.values():
                itens.sort(key=lambda x: x['left'])
                texto_linha = ' '.join(i['text'] for i in itens).lower()
                for alvo in termos_norm:
                    if alvo in texto_linha:
                        x1 = itens[0]['left']
                        y1 = min(i['top'] for i in itens)
                        x2 = max(i['left'] + i['width'] for i in itens)
                        y2 = max(i['top'] + i['height'] for i in itens)
                        for p in itens:
                            if alvo == p['text'].lower():
                                return (
                                    p['left'] + p['width'] // 2,
                                    p['top'] + p['height'] // 2,
                                    p,
                                )
                        return ((x1 + x2) // 2, (y1 + y2) // 2, itens[0])
            if time.monotonic() >= limite:
                return None
            time.sleep(0.35)

    def _clicar_texto(self, termos: tuple[str, ...], *, offset_x: int = 0, offset_y: int = 0, duplo: bool = False):
        achado = self._encontrar_texto(termos)
        if achado is None:
            raise RuntimeError(f'Não encontrei na tela: {termos[0]!r}.')
        x, y, _ = achado
        if duplo:
            pyautogui.doubleClick(x + offset_x, y + offset_y)
        else:
            pyautogui.click(x + offset_x, y + offset_y)
        self._esperar()
        return x, y

    def _confirmar_dialogos_sim(self, max_tentativas: int = 8):
        for _ in range(max_tentativas):
            self._checar_parada()
            achado = self._encontrar_texto(ROTULOS['btn_sim'], timeout=1.2)
            if achado is None:
                break
            pyautogui.click(achado[0], achado[1])
            self._esperar(0.4)

    def abrir_novo_orcamento(self, origem_filial: str):
        self._checar_parada()
        self._clicar_texto(ROTULOS['menu_venda'])
        self._esperar(0.35)
        self._clicar_texto(ROTULOS['item_orcamentos'])
        self._esperar(0.8)
        self._clicar_texto(ROTULOS['btn_novo'])
        self._esperar(0.8)

    def selecionar_cliente(self, cliente_codigo: str):
        self._checar_parada()
        self._clicar_texto(ROTULOS['campo_cliente'], offset_x=20, offset_y=22)
        pyautogui.hotkey('ctrl', 'a')
        pyautogui.write(str(cliente_codigo), interval=0.03)
        pyautogui.press('enter')
        self._esperar(0.5)
        self._cliente_preenchido = str(cliente_codigo)

    def ler_vendedor_atual(self) -> str:
        self._checar_parada()
        palavras, _ = self._ocr_palavras()
        ancora = self._encontrar_texto(ROTULOS['campo_vendedor'], timeout=2.0)
        if ancora is None:
            return ''
        _, y_anc, item_anc = ancora
        candidatos = [
            p['text']
            for p in palavras
            if y_anc + 6 <= p['top'] <= y_anc + 42
            and item_anc['left'] - 15 <= p['left'] <= item_anc['left'] + 280
        ]
        self._vendedor_lido = ' '.join(candidatos).strip()
        return self._vendedor_lido

    def inserir_item(self, sku: str, qtd: Decimal):
        self._checar_parada()
        pyautogui.press('f5')
        self._esperar(0.25)

        self._clicar_texto(ROTULOS['campo_codigo'], offset_x=15, offset_y=22)
        pyautogui.hotkey('ctrl', 'a')
        pyautogui.write(str(sku), interval=0.025)
        pyautogui.press('enter')
        self._esperar(0.35)

        self._clicar_texto(ROTULOS['campo_quantidade'], offset_x=15, offset_y=22)
        pyautogui.hotkey('ctrl', 'a')
        pyautogui.write(formatar(qtd), interval=0.025)
        pyautogui.press('enter')
        self._esperar(0.25)
        pyautogui.press('enter')
        self._esperar(0.35)

    def garantir_midia(self, midia_codigo: str):
        self._checar_parada()
        pyautogui.press('f3')
        self._esperar(0.35)
        self._clicar_texto(ROTULOS['campo_midia'], offset_x=15, offset_y=22)
        pyautogui.hotkey('ctrl', 'a')
        pyautogui.write(str(midia_codigo), interval=0.03)
        pyautogui.press('enter')
        self._esperar(0.35)
        self._midia_preenchida = str(midia_codigo)

    def buscar_custo_ultima_entrada(self):
        self._checar_parada()
        self._clicar_texto(ROTULOS['btn_busca_custo'])
        self._esperar(0.5)
        self._confirmar_dialogos_sim()

    def ler_resumo_tela(self) -> dict:
        """Lê total do orçamento, data/hora e itens visíveis na aba Produtos [F5]."""
        self._checar_parada()
        pyautogui.press('f5')
        self._esperar(0.4)
        palavras, _ = self._ocr_palavras()
        texto_completo = ' '.join(p['text'] for p in palavras)

        m_data = re.search(r'(\d{2}/\d{2}/\d{4})\s+(\d{2}:\d{2})', texto_completo)
        data_hora = f'{m_data.group(1)} {m_data.group(2)}' if m_data else None

        total_lido = None
        m_total = re.search(
            r'Total\s+do\s+Or[çc]amento[^0-9]{0,20}([0-9.,]+)',
            texto_completo,
            flags=re.IGNORECASE,
        )
        if m_total:
            total_lido = m_total.group(1)

        linhas = {}
        for p in palavras:
            linhas.setdefault(p['line_num'], []).append(p)
        itens = []
        for grupo in linhas.values():
            grupo.sort(key=lambda x: x['left'])
            linha_txt = ' '.join(i['text'] for i in grupo)
            m_item = re.match(
                r'^0*\d{1,3}\s+(\d{3,7})\b.+?\b(\d+[.,]\d{2})\s+[A-Z]{2,4}\s+(\d[\d.,]*)\s+(\d[\d.,]*)',
                linha_txt,
            )
            if m_item:
                itens.append({
                    'sku': m_item.group(1),
                    'quantidade': m_item.group(2),
                    'custo_unitario': m_item.group(3),
                    'subtotal': m_item.group(4),
                })

        return {
            'cliente': f'{self._cliente_preenchido} - MATRIZ' if self._cliente_preenchido else '',
            'midia': f'{self._midia_preenchida} - Cliente Ativo' if self._midia_preenchida else '',
            'data_hora': data_hora,
            'total_orcamento': total_lido,
            'itens': itens,
        }

    def gravar_orcamento(self) -> str:
        self._checar_parada()
        self._clicar_texto(ROTULOS['btn_gravar'])
        self._esperar(0.5)
        self._confirmar_dialogos_sim(max_tentativas=4)
        self._esperar(0.5)
        palavras, _ = self._ocr_palavras()
        texto = ' '.join(p['text'] for p in palavras)
        m_num = re.search(
            r'(?:or[çc]amento|c[óo]digo|n[úu]mero)[^0-9]{0,12}(\d{5,9})',
            texto,
            flags=re.IGNORECASE,
        )
        return m_num.group(1) if m_num else ''