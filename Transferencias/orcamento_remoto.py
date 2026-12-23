"""Driver de tela para Venda → Orçamentos/Pedidos de Venda no INTERSIG (via captura/OCR WinRT)."""
from __future__ import annotations

import ctypes
from decimal import Decimal
import re
import time

import captura as c
from layout import Layout
from remoto import exigir, ler, unico
from solicitacoes import formatar
from triagem import normalizar


COORD_EMPRESA = (80, 54)
COORD_CLIENTE = (50, 99)
COORD_CODIGO = (90, 622)
CAIXA_CODIGO = (42, 608, 152, 636)
COORD_QUANTIDADE = (230, 622)
COORD_BUSCA_CUSTO = (110, 240)
COORD_MIDIA = (485, 676)
COORD_MIDIA_LUPA = (560, 676)

_VK_MAP = {
    ',': 0xBC,
    '.': 0xBE,
    '-': 0xBD,
}


def classificar_dialogo(
    texto_normalizado: str,
    botoes_disponiveis,
    contexto: str = 'geral',
) -> tuple[str, str] | None:
    """Identifica um diálogo conhecido do orçamento e retorna (tipo, botao_alvo), ou None."""
    texto = normalizar(texto_normalizado or '')
    botoes = {normalizar(b) for b in (botoes_disponiveis or ()) if b}

    if 'ASSOCIADO' in texto and 'VENDEDOR' in texto:
        if 'NAO' in botoes:
            return 'cliente_vendedor', 'NAO'
        if 'OK' in botoes:
            return 'cliente_vendedor', 'OK'
        return None

    if ('RECALC' in texto or 'TRIBUTA' in texto) and 'SIM' in botoes:
        return 'recalculo_tributacao', 'SIM'

    if 'HISTORICO' in texto and ('CLIENTE' in texto or 'OK' in botoes or 'FECHAR' in botoes):
        if 'OK' in botoes:
            return 'historico_cliente', 'OK'
        if 'FECHAR' in botoes:
            return 'historico_cliente', 'FECHAR'
        return None

    if 'BLOQUEAD' in texto and 'OK' in botoes:
        return 'cliente_bloqueado', 'OK'

    if 'ENCOMENDA' in texto and 'OK' in botoes:
        return 'sob_encomenda', 'OK'

    if contexto == 'busca_custo' and (
        'CUSTO' in texto
        or 'ULTIMA ENTRADA' in texto
        or 'ATUALIZ' in texto
        or ('VALORES UNITARIOS' in texto and 'ALTERA' in texto)
    ):
        if 'SIM' in botoes:
            return 'busca_custo', 'SIM'
        if 'OK' in botoes:
            return 'busca_custo', 'OK'

    return None


def parse_itens_grade_orcamento(palavras) -> list[dict]:
    """Extrai itens (sku, quantidade, custo_unitario, subtotal) das linhas OCR da grade de produtos."""
    itens = []
    for linha in c.positioned_lines(palavras or ()):
        texto = ' '.join(w['text'] for w in linha).strip()
        if not texto:
            continue
        m = re.match(
            r'^(?:0*\d{1,3}\s+)?(\d{4,7})\b.+?\b(\d+(?:[.,]\d{1,4})?)\s+'
            r'(?:[A-Z]{2,4}\s+)?(\d[\d.]*,\d{2,6})\s+(\d[\d.]*,\d{2})\b',
            texto,
        )
        if not m:
            m = re.match(
                r'^(?:0*\d{1,3}\s+)?(\d{4,7})\b.+?\b(\d+(?:[.,]\d{1,4})?)\s*(?:[A-Z]{2,4})?$',
                texto,
            )
            if m:
                itens.append({
                    'sku': m.group(1),
                    'quantidade': m.group(2),
                    'custo_unitario': None,
                    'subtotal': None,
                })
            continue
        itens.append({
            'sku': m.group(1),
            'quantidade': m.group(2),
            'custo_unitario': m.group(3),
            'subtotal': m.group(4),
        })
    return itens


def eh_tela_orcamentos_venda(titulo: str) -> bool:
    """Confirma que o título é da tela de Orçamentos/Pedidos de Venda (e nunca de Compra)."""
    t = normalizar(titulo or '')
    return 'ORCAMENTOS' in t and 'COMPRA' not in t


def _centro_palavra(w, offset_x: int = 0, offset_y: int = 0) -> tuple[int, int]:
    alt = w.get('h', w.get('height', 0))
    return (
        offset_x + int(w['x'] / 2 + w['width'] / 4),
        offset_y + int(w['y'] / 2 + alt / 4),
    )


class DriverOrcamento:
    """Executa a Etapa 2 no RemoteApp usando captura.py, layout.py, remoto.py e OCR WinRT."""

    def __init__(self, app, *, pausa: float = 0.25, timeout: float = 8.0):
        self.app = app
        self.pausa = pausa
        self.timeout = timeout
        self.modal: int | None = None
        self._vendedor_lido = ''
        self._midia_lida = ''
        self._cliente_lido = ''
        self._contexto_dialogo = 'geral'
        self._tratando_dialogos = False

    def _checar_parada(self):
        if self.app is not None and getattr(self.app, 'parar', False):
            raise ValueError('Execução interrompida pelo operador.')

    def _esperar(self, segundos: float | None = None):
        time.sleep(self.pausa if segundos is None else segundos)

    def _janelas_sessao(self) -> list[int]:
        pid = self.app.pid
        return [
            w for w in c.enum(0)
            if w != self.app.h and c.pid(w) == pid and c.u.IsWindowVisible(w)
        ]

    def _dialogos(self) -> list[int]:
        encontrados = []
        for w in self._janelas_sessao():
            if w == self.modal:
                continue
            r = c.rect(w)
            if (r.right - r.left) >= 100 and (r.bottom - r.top) >= 40:
                encontrados.append(w)
        return encontrados

    def _garantir_visivel(self, w: int):
        self._checar_parada()
        exigir(
            c.u.IsWindowVisible(w) and not c.u.IsIconic(w) and c.pid(w) == self.app.pid,
            'Janela do orçamento indisponível.',
        )

    def _forcar_foco(self, w: int):
        """Tenta trazer a janela do RemoteApp ao primeiro plano mesmo com foreground lock."""
        if hasattr(c.u, 'BringWindowToTop'):
            c.u.BringWindowToTop(w)
        if not hasattr(c.u, 'GetWindowThreadProcessId') or not hasattr(c.u, 'AttachThreadInput'):
            c.u.SetForegroundWindow(w)
            return
        k32 = ctypes.windll.kernel32
        tid_atual = k32.GetCurrentThreadId()
        fg = c.u.GetForegroundWindow()
        tid_fg = c.u.GetWindowThreadProcessId(fg, None) if fg else 0
        tid_alvo = c.u.GetWindowThreadProcessId(w, None)
        anexos = []
        try:
            for tid in {tid_fg, tid_alvo}:
                if tid and tid != tid_atual:
                    if c.u.AttachThreadInput(tid_atual, tid, True):
                        anexos.append(tid)
            if hasattr(c.u, 'BringWindowToTop'):
                c.u.BringWindowToTop(w)
            c.u.SetForegroundWindow(w)
        finally:
            for tid in anexos:
                c.u.AttachThreadInput(tid_atual, tid, False)

    def _ativar_janela(self, w: int):
        self._garantir_visivel(w)
        aceitas = {w}
        if self.app is not None and getattr(self.app, 'h', None):
            aceitas.add(self.app.h)
        fg = c.u.GetForegroundWindow()
        if fg not in aceitas:
            if w == self.modal and not self._tratando_dialogos and self._dialogos():
                self._tratar_dialogos(contexto=self._contexto_dialogo, max_rodadas=4)
                fg = c.u.GetForegroundWindow()
        if fg not in aceitas:
            self._forcar_foco(w)
            for _ in range(10):
                self._checar_parada()
                fg = c.u.GetForegroundWindow()
                if fg in aceitas:
                    break
                time.sleep(0.15)
            if fg not in aceitas:
                _, tit_fg = c.info(fg) if fg else ('', '')
                detalhe = f' Em foco agora: {tit_fg.strip()}' if tit_fg else ''
                raise ValueError(f'Mantenha o Vendas em primeiro plano.{detalhe}')

    def _capturar(self, w: int | None = None):
        alvo = w or self.modal
        exigir(alvo is not None, 'Janela modal do orçamento não está aberta.')
        self._garantir_visivel(alvo)
        return c.capture(alvo)

    def _clicar(self, x: int, y: int, w: int | None = None, *, espera: float = 0.35):
        alvo_w = w or self.modal
        exigir(alvo_w is not None, 'Janela alvo não localizada para clique.')
        self._garantir_visivel(alvo_w)
        r = c.rect(alvo_w)
        exigir(0 <= x < r.right - r.left and 0 <= y < r.bottom - r.top, 'Clique fora da janela do orçamento.')
        lp = (int(y) << 16) | (int(x) & 0xFFFF)
        exigir(c.u.PostMessageW(alvo_w, 0x0201, 0x0001, lp), 'Falha ao enviar clique ao orçamento.')
        time.sleep(0.03)
        exigir(c.u.PostMessageW(alvo_w, 0x0202, 0, lp), 'Falha ao finalizar clique no orçamento.')
        if espera:
            time.sleep(espera)

    def _tecla(self, vk: int, w: int | None = None, *, espera: float = 0.08):
        alvo_w = w or self.modal
        exigir(alvo_w is not None, 'Janela alvo não localizada para teclado.')
        self._ativar_janela(alvo_w)
        scan = c.u.MapVirtualKeyW(vk, 0)
        flags = 1 if vk in (33, 34, 35, 36, 37, 38, 39, 40, 45, 46) else 0
        c.u.keybd_event(vk, scan, flags, 0)
        time.sleep(0.04)
        c.u.keybd_event(vk, scan, flags | 2, 0)
        if espera:
            time.sleep(espera)

    def _ctrl_a(self, w: int | None = None):
        alvo_w = w or self.modal
        exigir(alvo_w is not None, 'Janela alvo não localizada para Ctrl+A.')
        self._ativar_janela(alvo_w)
        c.u.keybd_event(0x11, 0, 0, 0)
        time.sleep(0.02)
        c.u.keybd_event(ord('A'), 0, 0, 0)
        time.sleep(0.03)
        c.u.keybd_event(ord('A'), 0, 2, 0)
        time.sleep(0.02)
        c.u.keybd_event(0x11, 0, 2, 0)
        time.sleep(0.05)

    def _limpar_campo(self, w: int | None = None, repeticoes: int = 12):
        """Limpa o campo ativo com End + Backspace (evita Ctrl+A, que dispara atalho no INTERSIG)."""
        alvo_w = w or self.modal
        self._tecla(35, alvo_w, espera=0.04)  # VK_END
        for _ in range(repeticoes):
            self._tecla(8, alvo_w, espera=0.03)

    def _digitar(self, texto: str, w: int | None = None):
        alvo_w = w or self.modal
        for ch in str(texto):
            if ch.isdigit() or ('A' <= ch.upper() <= 'Z'):
                vk = ord(ch.upper())
            elif ch in _VK_MAP:
                vk = _VK_MAP[ch]
            else:
                raise ValueError(f'Caractere não suportado na digitação remota: {ch!r}.')
            self._tecla(vk, alvo_w, espera=0.05)

    def _botoes_dialogo(self, imagem) -> list[tuple[str, tuple[int, int]]]:
        """Lê os possíveis botões na faixa inferior do diálogo (com fallback e releitura 2x)."""
        from PIL import ImageOps

        def extrair(recorte, y_offset: int, escala: int = 1):
            achados = []
            for w in c.words(recorte):
                t = normalizar(w['text']).strip('|[]()&.:,; ')
                if t in ('OK', 'SIM', 'NAO', 'FECHAR', 'CANCELAR'):
                    alt = w.get('h', w.get('height', 0))
                    cx = int((w['x'] / 2 + w['width'] / 4) / escala)
                    cy = y_offset + int((w['y'] / 2 + alt / 4) / escala)
                    achados.append((t, (cx, cy)))
            return achados

        for frac in (0.72, 0.45):
            y_corte = int(imagem.height * frac)
            recorte = imagem.crop((0, y_corte, imagem.width, imagem.height))
            botoes = extrair(recorte, y_corte, 1)
            if botoes:
                return botoes
            ampliado = ImageOps.autocontrast(recorte.convert('L')).resize(
                (recorte.width * 2, recorte.height * 2)
            )
            botoes = extrair(ampliado, y_corte, 2)
            if botoes:
                return botoes
        return []

    def _clicar_botao_dialogo(self, dlg: int, imagem, alvo: str):
        alvo_norm = normalizar(alvo)
        candidatos = [pos for nome, pos in self._botoes_dialogo(imagem) if nome == alvo_norm]
        exigir(candidatos, f'Botão {alvo!r} não localizado no diálogo do orçamento.')
        x, y = candidatos[0]
        self._clicar(x, y, w=dlg, espera=0.4)

    def _tratar_dialogos(self, contexto: str = 'geral', max_rodadas: int = 8):
        self._contexto_dialogo = contexto
        if self._tratando_dialogos:
            return
        self._tratando_dialogos = True
        ja_tratou = False
        try:
            for _ in range(max_rodadas):
                self._checar_parada()
                dlgs = self._dialogos()
                if not dlgs:
                    tentativas = 4 if (ja_tratou or contexto == 'cliente') else 1
                    passo = 0.16 if (ja_tratou or contexto == 'cliente') else 0.2
                    for _ in range(tentativas):
                        time.sleep(passo)
                        self._checar_parada()
                        dlgs = self._dialogos()
                        if dlgs:
                            break
                    if not dlgs:
                        break
                tratou = False
                for dlg in dlgs:
                    _, titulo = c.info(dlg)
                    r = c.rect(dlg)
                    imagem = c.capture(dlg)
                    palavras = c.words(imagem)
                    texto_norm = normalizar(f'{titulo or ""} ' + ' '.join(w['text'] for w in palavras))
                    botoes = [nome for nome, _ in self._botoes_dialogo(imagem)]
                    if not botoes and (r.bottom - r.top) <= 75 and (r.right - r.left) <= 420:
                        continue
                    acao = classificar_dialogo(texto_norm, botoes, contexto=contexto)
                    if acao is None:
                        resumo = ' '.join(w['text'] for w in palavras[:20]).strip()
                        raise ValueError(
                            f'Diálogo inesperado no orçamento: {(titulo or "sem título").strip()} '
                            f'({r.right - r.left}x{r.bottom - r.top}) | botões={botoes} | {resumo}'
                        )
                    _, botao = acao
                    self._clicar_botao_dialogo(dlg, imagem, botao)
                    time.sleep(0.35)
                    tratou = True
                    ja_tratou = True
                    break
                if not tratou:
                    break
        finally:
            self._tratando_dialogos = False

    def _achar_texto_em_faixa(self, imagem, termos: tuple[str, ...], box: tuple[int, int, int, int]) -> tuple[int, int] | None:
        x0, y0, x1, y1 = box
        palavras = c.words(imagem.crop((max(0, x0), max(0, y0), min(imagem.width, x1), min(imagem.height, y1))))
        termos_norm = tuple(normalizar(t) for t in termos)
        for linha in c.positioned_lines(palavras):
            texto_linha = normalizar(' '.join(w['text'] for w in linha))
            if any(t in texto_linha for t in termos_norm):
                for w in linha:
                    if any(t == normalizar(w['text']) or t in normalizar(w['text']) for t in termos_norm):
                        return _centro_palavra(w, max(0, x0), max(0, y0))
                return _centro_palavra(linha[0], max(0, x0), max(0, y0))
        return None

    def _garantir_aba(self, aba: str):
        imagem = self._capturar()
        termos = ('PRODUTOS', 'F5') if aba == 'F5' else ('VENDEDORES', 'INDICACOES', 'F3')
        faixa = (0, max(0, imagem.height - 65), imagem.width, imagem.height)
        pos = self._achar_texto_em_faixa(imagem, termos, faixa)
        if pos is not None:
            self._clicar(*pos, espera=0.35)
        else:
            self._tecla(116 if aba == 'F5' else 114, espera=0.35)

    def abrir_novo_orcamento(self, origem_filial: str):
        self._checar_parada()
        # Reaproveita a janela modal se já estiver aberta (ex.: retomada de checkpoint).
        modais_abertas = [
            w for w in self._janelas_sessao()
            if (c.rect(w).right - c.rect(w).left) >= 900 and (c.rect(w).bottom - c.rect(w).top) >= 600
        ]
        if modais_abertas:
            modal = modais_abertas[0]
        else:
            self.app.ativar()
            titulo = self.app.titulo()
            if not eh_tela_orcamentos_venda(titulo):
                a = self.app.tela()
                menu_y = Layout.de(a).topo(28)
                palavras_menu = c.words(a.crop((0, menu_y, min(a.width, 900), Layout.de(a).topo(57))))
                candidatas = [i for i in palavras_menu if normalizar(i['text']) == 'VENDA']
                exigir(candidatas, 'Menu Venda não localizado no Vendas remoto.')
                w = unico(candidatas)
                self.app.escolher(
                    int(w['x'] / 2 + w['width'] / 4),
                    int(menu_y + w['y'] / 2 + w.get('h', w.get('height', 0)) / 4),
                    r'Or[çc]amentos/Pedidos.*',
                )
                for _ in range(10):
                    titulo = self.app.titulo()
                    if eh_tela_orcamentos_venda(titulo):
                        break
                    time.sleep(0.35)
                exigir(eh_tela_orcamentos_venda(titulo),
                       'Tela de Orçamentos/Pedidos de Venda não confirmada.')

            a = self.app.tela()
            l = Layout.de(a)
            pos_novo = self._achar_texto_em_faixa(a, ('NOVO',), l.caixa((500, 58, 1150, 130), horizontal='estender'))
            exigir(pos_novo is not None, 'Botão Novo não localizado na tela de Orçamentos de Venda.')
            self.app.clicar(*pos_novo)

            modal = None
            limite = time.monotonic() + self.timeout
            while time.monotonic() < limite:
                self._checar_parada()
                candidatas = [
                    w for w in self._janelas_sessao()
                    if (c.rect(w).right - c.rect(w).left) >= 900 and (c.rect(w).bottom - c.rect(w).top) >= 600
                ]
                if candidatas:
                    modal = candidatas[0]
                    break
                time.sleep(0.3)
        exigir(modal is not None, 'Janela modal do novo orçamento não abriu.')
        self.modal = modal
        time.sleep(0.5)

        imagem = self._capturar()
        empresa_txt = normalizar(ler(imagem, (15, 38, 220, 72)))
        if 'FILIAL SC' not in empresa_txt and str(origem_filial) not in empresa_txt:
            self._clicar(*COORD_EMPRESA, espera=0.45)
            popups = self._dialogos()
            if popups:
                popup = popups[0]
                img_pop = c.capture(popup)
                for linha in c.positioned_lines(c.words(img_pop)):
                    txt_linha = normalizar(' '.join(w['text'] for w in linha))
                    if 'FILIAL SC' in txt_linha or str(origem_filial) in txt_linha:
                        self._clicar(*_centro_palavra(linha[0]), w=popup, espera=0.45)
                        break
            imagem = self._capturar()
            empresa_txt = normalizar(ler(imagem, (15, 38, 220, 72)))
            exigir('FILIAL SC' in empresa_txt or str(origem_filial) in empresa_txt,
                   'Não foi possível confirmar a Empresa 07 / FILIAL SC no orçamento.')

    def selecionar_cliente(self, cliente_codigo: str):
        self._checar_parada()
        self._tratar_dialogos(contexto='cliente', max_rodadas=8)
        imagem = self._capturar()
        atual = ler(imagem, (15, 82, 540, 122)).strip()
        if str(cliente_codigo) in normalizar(atual):
            self._cliente_lido = atual
            return
        self._clicar(*COORD_CLIENTE, espera=0.25)
        self._limpar_campo(repeticoes=12)
        self._digitar(str(cliente_codigo))
        self._tecla(13, espera=0.5)
        self._tratar_dialogos(contexto='cliente', max_rodadas=8)
        imagem = self._capturar()
        cliente_txt = ler(imagem, (15, 82, 540, 122)).strip()
        exigir(str(cliente_codigo) in normalizar(cliente_txt),
               f'Cliente {cliente_codigo} não confirmado no orçamento: {cliente_txt!r}.')
        self._cliente_lido = cliente_txt

    def ler_vendedor_atual(self) -> str:
        self._checar_parada()
        imagem = self._capturar()
        txt_topo = ler(imagem, (540, 82, 820, 118)).strip()
        if re.search(r'\b\d{1,5}\b', txt_topo):
            self._vendedor_lido = txt_topo
            return txt_topo
        pos_vend = self._achar_texto_em_faixa(imagem, ('VENDEDOR',), (500, 68, 860, 130))
        if pos_vend is None:
            pos_vend = self._achar_texto_em_faixa(imagem, ('VENDEDOR',), (0, 120, 560, 220))
        if pos_vend is None:
            self._garantir_aba('F3')
            imagem = self._capturar()
            pos_vend = self._achar_texto_em_faixa(imagem, ('VENDEDOR',), (0, 240, 700, 480))
        if pos_vend is not None:
            vx, vy = pos_vend
            txt = ler(imagem, (max(0, vx - 60), vy + 6, min(imagem.width, vx + 320), vy + 36)).strip()
            if txt:
                self._vendedor_lido = txt
                return txt
        self._vendedor_lido = ''
        return ''

    def _grade_invertida(self, grade_img):
        from PIL import ImageOps
        return ImageOps.invert(grade_img.convert('L')).resize(
            (grade_img.width * 2, grade_img.height * 2)
        )

    def _sku_na_grade(self, imagem, sku: str) -> bool:
        from PIL import ImageOps
        padrao = rf'\b{re.escape(str(sku))}\b'
        caixa = (15, 250, min(imagem.width - 15, 1080), 595)
        grade_txt = ler(imagem, caixa)
        if re.search(padrao, grade_txt):
            return True
        grade_img = imagem.crop(caixa)
        inv_txt = ' '.join(w['text'] for w in c.words(self._grade_invertida(grade_img)))
        if re.search(padrao, inv_txt):
            return True
        # Na linha azul selecionada, a divisória vertical direita pode virar '1' no OCR geral.
        col_cod = imagem.crop((60, 290, min(imagem.width, 152), min(imagem.height, 560)))
        col_inv = ' '.join(w['text'] for w in c.words(ImageOps.expand(self._grade_invertida(col_cod), 12, 'white')))
        return bool(re.search(padrao, col_inv))

    def _ler_itens_grade(self, imagem) -> list[dict]:
        from PIL import ImageOps
        grade_img = imagem.crop((15, 250, min(imagem.width - 15, 1080), 595))
        itens_norm = parse_itens_grade_orcamento(c.words(grade_img))
        itens_inv = parse_itens_grade_orcamento(c.words(self._grade_invertida(grade_img)))
        por_sku = {i['sku']: i for i in itens_norm}
        codigos_coluna = None
        qtds_por_sku = {}
        for item in itens_inv:
            sku = item['sku']
            if sku not in por_sku and sku.endswith('1') and len(sku) >= 5:
                if codigos_coluna is None:
                    col_cod = imagem.crop((60, 290, min(imagem.width, 152), min(imagem.height, 560)))
                    col_inv = ' '.join(
                        w['text'] for w in c.words(ImageOps.expand(self._grade_invertida(col_cod), 12, 'white'))
                    )
                    lista_cods = re.findall(r'\b\d{4,7}\b', col_inv)
                    codigos_coluna = set(lista_cods)
                    col_qtd = imagem.crop((530, 290, min(imagem.width, 615), min(imagem.height, 560)))
                    col_qtd_inv = ' '.join(
                        w['text'] for w in c.words(ImageOps.expand(self._grade_invertida(col_qtd), 12, 'white'))
                    )
                    lista_qtds = re.findall(r'\d+(?:[.,]\d{1,4})?', col_qtd_inv)
                    if len(lista_cods) == len(lista_qtds):
                        qtds_por_sku = dict(zip(lista_cods, lista_qtds))
                if sku[:-1] in codigos_coluna and sku not in codigos_coluna:
                    sku = sku[:-1]
                    item = dict(item, sku=sku)
                    if sku in qtds_por_sku:
                        item['quantidade'] = qtds_por_sku[sku]
            if sku not in por_sku:
                por_sku[sku] = item
            elif por_sku[sku].get('custo_unitario') is None and item.get('custo_unitario') is not None:
                por_sku[sku] = item
        return list(por_sku.values())

    @staticmethod
    def _limpar_caret_imagem(recorte):
        """Remove a barra vertical fina do cursor '|' (que é mais alta que os dígitos) sem tocar em '1'."""
        cinza = recorte.convert('L')
        w, h = cinza.size
        px = cinza.load()
        colunas_caret = []
        for x in range(w):
            pretos = sum(1 for y in range(h) if px[x, y] < 80)
            # O caret real atravessa quase toda a altura interna do campo (dígitos são menores e têm cor/antialiasing).
            if pretos >= int(h * 0.58):
                colunas_caret.append(x)
        if not colunas_caret:
            return recorte
        copia = recorte.copy()
        p = copia.load()
        for x in colunas_caret:
            # Só apaga se for traço fino (<= 2px de largura).
            if sum(1 for dx in (-2, -1, 0, 1, 2) if (x + dx) in colunas_caret) <= 2:
                for y in range(h):
                    p[x, y] = (255, 255, 255)
        return copia

    def _ler_codigo_campo(self, imagem) -> str:
        txt = ler(imagem, CAIXA_CODIGO).strip()
        if txt and re.sub(r'\D', '', re.sub(r'[|lI\s]', '', txt)):
            sub = imagem.crop(CAIXA_CODIGO)
            # Retira a borda azul do campo antes de procurar o caret interno.
            interno = sub.crop((6, 5, max(7, sub.width - 10), max(6, sub.height - 5)))
            limpo_img = self._limpar_caret_imagem(interno)
            if limpo_img is not interno:
                from PIL import ImageOps
                amp = ImageOps.expand(limpo_img.resize((limpo_img.width * 3, limpo_img.height * 3)), 10, 'white')
                txt_sem_caret = ' '.join(w['text'] for w in c.words(amp)).strip()
                if txt_sem_caret:
                    return txt_sem_caret
        return txt

    def inserir_item(self, sku: str, qtd: Decimal):
        self._checar_parada()
        self._garantir_aba('F5')
        if self._sku_na_grade(self._capturar(), sku):
            return
        sku_str = str(sku).strip()
        confirmou_codigo = False
        for tentativa in range(2):
            self._ativar_janela(self.modal)
            self._clicar(*COORD_CODIGO, espera=0.35 + tentativa * 0.15)
            self._limpar_campo(repeticoes=12)
            self._digitar(sku_str)
            codigo_lido = ''
            for _ in range(6):
                time.sleep(0.2)
                codigo_lido = self._ler_codigo_campo(self._capturar()).strip()
                limpo = re.sub(r'[|lI\s]', '', codigo_lido)
                if re.sub(r'\D', '', limpo) == sku_str:
                    confirmou_codigo = True
                    break
            if confirmou_codigo:
                break
        exigir(
            confirmou_codigo,
            f'SKU {sku} não confirmado no campo Código do orçamento (lido: {codigo_lido!r}).',
        )
        self._tecla(13, espera=0.45)
        self._tratar_dialogos(contexto='item', max_rodadas=4)

        self._digitar(formatar(qtd))
        for _ in range(4):
            self._tecla(13, espera=0.18)
        time.sleep(0.35)
        self._tratar_dialogos(contexto='item', max_rodadas=3)

        imagem = self._capturar()
        exigir(self._sku_na_grade(imagem, sku),
               f'SKU {sku} não confirmado na grade do orçamento após inclusão.')

    def garantir_midia(self, midia_codigo: str):
        self._checar_parada()
        self._garantir_aba('F3')
        imagem = self._capturar()
        pos = self._achar_texto_em_faixa(
            imagem,
            ('MIDIA', 'M IDIA', 'IDIA'),
            (0, 230, imagem.width, imagem.height),
        )
        if pos is not None:
            mx, my = pos
            lupa_x, lupa_y = mx + 90, my + 20
            caixa_val = (max(0, mx - 20), max(0, my + 6), min(imagem.width, mx + 310), min(imagem.height, my + 40))
        else:
            lupa_x, lupa_y = COORD_MIDIA_LUPA
            caixa_val = (430, 660, min(imagem.width, 780), min(imagem.height, 700))

        cod = str(midia_codigo).strip()

        def midia_ok(txt: str) -> bool:
            norm = normalizar(txt)
            if re.search(rf'\b{re.escape(cod)}\b', norm):
                return True
            # O cursor '|' encostado à esquerda de '42' faz o OCR ler '142' junto à descrição 'CLIENTE ATIVO'.
            return cod == '42' and 'CLIENTE ATIVO' in norm

        def ler_midia(img) -> str:
            from PIL import ImageOps
            txt = ler(img, caixa_val).strip()
            if midia_ok(txt):
                return txt
            rec = img.crop(caixa_val)
            amp = ImageOps.autocontrast(rec.convert('L')).resize((rec.width * 2, rec.height * 2))
            return ' '.join(w['text'] for w in c.words(amp)).strip() or txt

        atual = ler_midia(imagem)
        if not midia_ok(atual):
            self._clicar(lupa_x, lupa_y, espera=0.7)
            dlgs_midia = [w for w in self._dialogos() if 'MIDIA' in normalizar(c.info(w)[1] or '')]
            if not dlgs_midia:
                self._clicar(*COORD_MIDIA_LUPA, espera=0.7)
                dlgs_midia = [w for w in self._dialogos() if 'MIDIA' in normalizar(c.info(w)[1] or '')]
            exigir(dlgs_midia, 'Janela de seleção de Mídias não abriu na aba F3.')
            dlg_m = dlgs_midia[0]
            img_d = c.capture(dlg_m)
            pos_cod = None
            for wd in c.words(img_d):
                if wd['text'].strip() == cod:
                    alt = wd.get('h', wd.get('height', 0))
                    pos_cod = (int(wd['x'] / 2 + wd['width'] / 4), int(wd['y'] / 2 + alt / 4))
                    break
            exigir(pos_cod is not None, f'Mídia {cod} não encontrada na janela de Mídias.')
            self._clicar(pos_cod[0] + 40, pos_cod[1], w=dlg_m, espera=0.25)
            self._tecla(13, w=dlg_m, espera=0.5)
            self._tratar_dialogos(contexto='midia', max_rodadas=4)
            imagem = self._capturar()
            atual = ler_midia(imagem)
        exigir(midia_ok(atual), f'Mídia {cod} não confirmada na aba F3: {atual!r}.')
        if cod == '42' and not re.search(r'\b42\b', atual) and 'CLIENTE ATIVO' in normalizar(atual):
            atual = '42 CLIENTE ATIVO'
        self._midia_lida = atual

    def buscar_custo_ultima_entrada(self):
        self._checar_parada()
        imagem = self._capturar()
        pos = self._achar_texto_em_faixa(imagem, ('BUSCA CUSTO',), (0, 190, 420, 290))
        if pos is None:
            self._garantir_aba('F5')
            imagem = self._capturar()
            pos = self._achar_texto_em_faixa(imagem, ('BUSCA CUSTO',), (0, 190, 420, 290))
        if pos is not None:
            self._clicar(COORD_BUSCA_CUSTO[0], pos[1], espera=0.45)
        else:
            self._clicar(*COORD_BUSCA_CUSTO, espera=0.45)
        self._tratar_dialogos(contexto='busca_custo', max_rodadas=6)

    def ler_resumo_tela(self) -> dict:
        """Lê cliente, mídia, data/hora, total e itens visíveis na aba Produtos [F5]."""
        self._checar_parada()
        self._garantir_aba('F5')
        imagem = self._capturar()

        cliente_txt = ler(imagem, (15, 82, 540, 122)).strip() or self._cliente_lido
        topo_txt = ler(imagem, (0, 0, imagem.width, 180))
        m_data = re.search(r'(\d{2}/\d{2}/\d{4})\s+(\d{2}:\d{2}(?::\d{2})?)', topo_txt)
        data_hora = f'{m_data.group(1)} {m_data.group(2)}' if m_data else None

        rodape_txt = ler(imagem, (0, max(0, imagem.height - 180), imagem.width, imagem.height))
        m_total = re.search(
            r'Total(?:\s+do\s+Or\S*(?:\s*mento)?|\s+geral)?[^0-9]{0,20}(\d{1,3}(?:\.\d{3})*,\d{2})',
            rodape_txt,
            flags=re.IGNORECASE,
        )
        total_lido = m_total.group(1) if m_total else None

        itens = self._ler_itens_grade(imagem)

        return {
            'cliente': cliente_txt,
            'midia': self._midia_lida,
            'data_hora': data_hora,
            'total_orcamento': total_lido,
            'itens': itens,
        }

    def gravar_orcamento(self) -> str:
        self._checar_parada()
        imagem = self._capturar()
        pos = self._achar_texto_em_faixa(
            imagem,
            ('GRAVAR',),
            (int(imagem.width * 0.6), 0, imagem.width, 130),
        )
        exigir(pos is not None, 'Botão Gravar não localizado na janela do orçamento.')
        self._clicar(*pos, espera=0.6)
        self._tratar_dialogos(contexto='gravar', max_rodadas=6)

        limite = time.monotonic() + 6.0
        while time.monotonic() < limite and self.modal is not None and c.u.IsWindowVisible(self.modal):
            self._checar_parada()
            self._tratar_dialogos(contexto='gravar', max_rodadas=2)
            time.sleep(0.35)

        if self.modal is not None and c.u.IsWindowVisible(self.modal):
            imagem_pos = self._capturar()
            texto = ler(imagem_pos, (0, 0, imagem_pos.width, 160))
            m_num = re.search(
                r'(?:or[çc]amento|c[óo]digo|n[úu]mero)[^0-9]{0,12}(\d{5,9})',
                texto,
                flags=re.IGNORECASE,
            )
            return m_num.group(1) if m_num else ''

        # Após gravar, o INTERSIG fecha a modal e exibe o orçamento no topo da grade [Orçamentos].
        self.modal = None
        if self.app is not None and hasattr(self.app, 'tela'):
            tela = self.app.tela()
            primeira_linha = ler(tela, (80, 145, 280, 185))
            m_cod = re.search(r'\b(\d{6,9})\b', primeira_linha)
            if m_cod:
                return m_cod.group(1)
        return ''
