"""Consulta assistida do RemoteApp no layout SC. Somente filtros e navegação."""
import ctypes
import re
import time
from collections import Counter
from PIL import Image, ImageOps
from datetime import datetime
from triagem import selecionar, normalizar
import captura as c
from layout import Layout


def exigir(ok, msg):
    if not ok:
        raise ValueError(msg)


def ler(a, box=None):
    return ' '.join(w['text'] for w in c.words(a.crop(box) if box else a))


def unico(seq):
    itens = list(seq)
    exigir(len(itens) == 1, 'Janela ou opção ambígua. Verifique o Vendas remoto.')
    return itens[0]


def numero_faturamento(texto):
    m = re.fullmatch(r'(?:F-?)?(\d+)', texto.strip(), re.I)
    if not m:
        return None
    return m[1].lstrip('0') or '0'


def faturamento_detalhe(a):
    candidatos = set()
    cabecalho_reconhecido = False
    for caixa in ((0, 100, 570, 153), (0, 105, 820, 160)):
        texto = normalizar(ler(a, Layout.de(a).caixa(caixa)))
        cabecalho_reconhecido |= 'FILIAL SC' in texto and 'FATURAMENTO' in texto
        fat = re.search(r'FATURAMENTO\s*:\s*F[- ]?(\d{9})(?!\d)', texto)
        if fat and 'FILIAL SC' in texto:
            candidatos.add(numero_faturamento(fat[1]))
    if cabecalho_reconhecido and isinstance(a, Image.Image):
        votos = Counter()
        for caixa, escala in (((270, 110, 356, 143), 3), ((276, 115, 354, 139), 4)):
            recorte = a.crop(Layout.de(a).caixa(caixa))
            for im in (
                recorte,
                ImageOps.autocontrast(recorte.convert('L')),
                ImageOps.autocontrast(recorte.getchannel('R')),
            ):
                im = ImageOps.expand(im.resize((im.width * escala, im.height * escala)), 12, 'white')
                texto = ler(im).strip()
                m = re.fullmatch(r'(?:[FE*][- ]?)?(\d{9})', texto, re.I)
                if m:
                    votos[numero_faturamento(m[1])] += 1
        if len(votos) == 1 and next(iter(votos.values())) >= 2:
            numero = next(iter(votos))
            if not candidatos or candidatos == {numero}:
                return numero
            return None
        if votos and (len(votos) > 1 or set(votos) != candidatos):
            return None
    return next(iter(candidatos)) if len(candidatos) == 1 else None


def cor_indicativa(imagem, linha):
    """Estima a cor de fundo da linha OCR; seleção e mistura ficam indefinidas."""
    y = int(sum((w['y'] + w['h'] / 2) / 2 for w in linha) / len(linha))
    candidatos = Counter()
    for yy in range(max(0, y - 7), min(imagem.height, y + 8), 2):
        contagem = Counter()
        for x in range(0, int(imagem.width * 0.85), 3):
            r, g, b = imagem.getpixel((x, yy))[:3]
            if min(r, g, b) >= 245:
                contagem['branca'] += 1
            elif g > r + 18 and g > b + 12:
                contagem['verde'] += 1
            elif b > g + 20 and r >= g - 15 and abs(r - b) < 100:
                contagem['roxa'] += 1
            else:
                contagem['indefinida'] += 1
        if contagem:
            cor, n = contagem.most_common(1)[0]
            if cor != 'indefinida' and n / sum(contagem.values()) >= 0.75:
                candidatos[cor] += 1
    if len(candidatos) == 1:
        cor, n = candidatos.most_common(1)[0]
        if n >= 2:
            return cor
    return 'indefinida'


class Remoto:
    def __init__(self, *, permitir_modal=False):
        candidatas = [
            w for w in c.enum(0)
            if c.u.IsWindowVisible(w)
            and c.info(w)[0] == 'RAIL_WINDOW'
            and c.info(w)[1].startswith('INTERSIG Vendas')
        ]
        exigir(candidatas, 'Abra o Vendas remoto na filial SC para consultar.')
        self.h = unico(candidatas)
        self.pid = c.pid(self.h)
        self.parar = False
        self.tamanho_capturado = None
        if not permitir_modal:
            self.tela()

    def outras(self):
        return [w for w in c.enum(0) if w != self.h and c.pid(w) == self.pid and c.u.IsWindowVisible(w)]

    @staticmethod
    def dica_limite(w):
        classe, titulo = c.info(w)
        r = c.rect(w)
        return (
            classe == 'RAIL_WINDOW'
            and r.right - r.left <= 260
            and r.bottom - r.top <= 100
            and bool(
                re.fullmatch(
                    r'Pressione \[ENTER\] para atualizar a tela\s+'
                    r'\(Deixar 0 \(zero\) para ilimitado\)(?: \([^)]*\))?',
                    titulo,
                )
            )
        )

    def verificar(self, w, ignorar_extras=False):
        exigir(not self.parar, 'Consulta interrompida.')
        outras = self.outras()
        if w == self.h and outras:
            for _ in range(10):
                time.sleep(0.3)
                exigir(not self.parar, 'Consulta interrompida.')
                outras = self.outras()
                if not outras:
                    break
        esperadas = [] if w == self.h else [w]
        principal_ok = (
            c.u.IsWindowVisible(self.h)
            and not c.u.IsIconic(self.h)
            and c.pid(self.h) == self.pid
            and c.info(self.h)[1].startswith('INTERSIG Vendas')
        )
        if not principal_ok:
            raise ValueError('Sessão mudou ou há diálogo aberto.')
        extras_ok = (w in outras) if ignorar_extras else (outras == esperadas)
        if not extras_ok:
            detalhes = []
            for j in outras[:3]:
                cls, tit = c.info(j)
                rj = c.rect(j)
                nome = (tit or cls).strip()
                detalhes.append(f'{nome} ({rj.right - rj.left}x{rj.bottom - rj.top})')
            raise ValueError(f'Sessão mudou ou há diálogo aberto: {"; ".join(detalhes)}.')
        r = c.rect(self.h)
        exigir(
            (r.right - r.left) >= 800 and (r.bottom - r.top) >= 600,
            'Aumente ou maximize a janela do Vendas remoto.',
        )

    def tela(self):
        self.verificar(self.h)
        imagem = c.capture(self.h)
        exigir(self.tamanho_capturado in (None, imagem.size),
               'A janela foi redimensionada durante a automação. Repita a consulta.')
        exigir(Layout.de(imagem).deslocamento_baixo is not None,
               'A moldura do Vendas não foi reconhecida na captura.')
        self.tamanho_capturado = imagem.size
        return imagem

    def clicar(self, x, y, w=None, restaurar_cursor=False, ignorar_extras=False):
        w = w or self.h
        if ignorar_extras:
            self.verificar(w, ignorar_extras=True)
        else:
            self.verificar(w)
        r = c.rect(w)
        if w == self.h:
            exigir((r.right - r.left, r.bottom - r.top) == self.tamanho_capturado,
                   'A janela foi redimensionada após a leitura. Repita a consulta.')
        exigir(0 <= x < r.right - r.left and 0 <= y < r.bottom - r.top, 'Clique fora da janela confirmada.')
        lp = (int(y) << 16) | (int(x) & 0xFFFF)
        exigir(c.u.PostMessageW(w, 0x0201, 0x0001, lp), 'Falha ao enviar clique à janela remota.')
        time.sleep(0.03)
        exigir(c.u.PostMessageW(w, 0x0202, 0, lp), 'Falha ao finalizar clique na janela remota.')
        time.sleep(0.42)

    def clicar_texto_em_faixa(self, a, termos, box):
        """Encontra um texto via OCR dentro de `box` e clica no centro dele."""
        x0, y0, x1, y1 = box
        palavras = c.words(a.crop(box))
        termos_norm = [normalizar(t) for t in termos]
        for w in palavras:
            if normalizar(w['text']) in termos_norm:
                cx = x0 + int((w['x'] + w['width'] / 2) / 2)
                cy = y0 + int((w['y'] + w.get('h', w.get('height', 0)) / 2) / 2)
                self.clicar(cx, cy)
                return True
        return False

    def tecla(self, k):
        self.verificar(self.h)
        exigir(k in [8, 9, 13, 36, 38, 40] or 48 <= k <= 57, 'Tecla indisponível.')
        exigir(c.u.GetForegroundWindow() == self.h, 'Mantenha o Vendas em primeiro plano.')
        scan = c.u.MapVirtualKeyW(k, 0)
        flags = 1 if k in (36, 38, 40) else 0
        c.u.keybd_event(k, scan, flags, 0)
        time.sleep(0.06)
        c.u.keybd_event(k, scan, flags | 2, 0)
        time.sleep(0.15)

    def ativar(self):
        self.verificar(self.h)
        if c.u.GetForegroundWindow() != self.h:
            c.u.SetForegroundWindow(self.h)
            for _ in range(5):
                if c.u.GetForegroundWindow() == self.h:
                    break
                time.sleep(0.2)
            exigir(
                c.u.GetForegroundWindow() == self.h,
                'Coloque o Vendas remoto em primeiro plano para abrir a consulta.',
            )

    def escolher(self, x, y, opcao):
        self.ativar()
        self.clicar(x, y)
        janelas = self.outras()
        for _ in range(5):
            if janelas:
                break
            time.sleep(0.2)
            janelas = self.outras()
        if len(janelas) > 1:
            # Ignora tooltips passageiros (ex.: dicas amarelas do RemoteApp abertas sobre ícones)
            # escolhendo apenas a janela de menu que contém a opção procurada.
            candidatas_menu = []
            for j in janelas:
                aj = c.capture(j)
                if aj.width >= 480 or aj.height >= 500:
                    continue
                linhas_j = [
                    l for l in c.positioned_lines(c.words(aj))
                    if re.fullmatch(opcao, ' '.join(i['text'] for i in l), re.I)
                ]
                if len(linhas_j) == 1:
                    candidatas_menu.append((j, aj, linhas_j[0]))
            exigir(len(candidatas_menu) == 1, 'Menu inesperado.')
            w, a, linha = candidatas_menu[0]
            self.clicar(45, int(linha[0]['y'] / 2) + 4, w, ignorar_extras=True)
            time.sleep(0.6)
            return
        w = unico(janelas)
        a = c.capture(w)
        exigir(a.width < 480 and a.height < 500, 'Menu inesperado.')
        linha = unico(
            l for l in c.positioned_lines(c.words(a))
            if re.fullmatch(opcao, ' '.join(i['text'] for i in l), re.I)
        )
        self.clicar(45, int(linha[0]['y'] / 2) + 4, w)
        time.sleep(0.6)

    def titulo(self):
        a = self.tela()
        t = ler(a, (0, 0, min(a.width, 820), 24))
        exigir('INTERSIG Vendas' in t and 'FILIAL SC' in t, 'Confirme a filial SC.')
        return t

    def abrir(self, compra=False):
        self.ativar()
        t = self.titulo()
        alvo = 'Pedidos de Compra' if compra else 'Gerenciador de faturamentos'
        if alvo not in t:
            nome = 'Compra' if compra else 'Faturamento'
            a = self.tela()
            menu_y = Layout.de(a).topo(28)
            palavras_menu = c.words(a.crop((0, menu_y, min(a.width, 900), Layout.de(a).topo(57))))
            candidatas = [i for i in palavras_menu if i['text'] == nome]
            exigir(candidatas, 'Barra de menu do Vendas não localizada. Feche diálogos abertos na Filial SC.')
            w = unico(candidatas)
            self.escolher(
                int(w['x'] / 2 + w['width'] / 4),
                int(menu_y + w['y'] / 2 + w.get('h', w.get('height', 0)) / 4),
                r'Orçamentos/Pedidos\.+' if compra else r'Gerenciador de faturamentos?\.+',
            )
        for _ in range(10):
            if alvo in self.titulo():
                return
            time.sleep(0.35)
        raise ValueError('Não foi possível confirmar a consulta solicitada.')

    @staticmethod
    def todos(a):
        return ler(a, Layout.de(a).caixa((996, 177, 1097, 198), horizontal='direita')) in ('TODOS', '(TODOS)')

    def conferir_grade(self, a, inicio, fim):
        l = Layout.de(a)
        campo_limite = ler(a, l.caixa((0, 549, 250, 583), vertical='baixo'))
        limite = re.search(r'Limite de Registros\s*:?\s*(\d+)\b', campo_limite, re.I)
        if not limite:
            campo_limite = ler(a, l.caixa((60, 557, 250, 580), vertical='baixo'))
            limite = re.search(r'Limite de Registros\s*:?\s*(\d+)\b', campo_limite, re.I)
        exigir(
            'Gerenciador de faturamentos' in ler(a, (0, 0, 820, 32))
            and re.fullmatch(r'\(?07\s*[/|]\s*FILIAL SC\)?', ler(a, Layout.de(a).caixa((13, 129, 141, 153))))
            and self.todos(a)
            and ler(a, Layout.de(a).caixa((145, 130, 235, 155))) == inicio
            and ler(a, Layout.de(a).caixa((280, 130, 370, 155))) == fim
            and limite,
            'Tela, período, limite ou filtros alterados.',
        )
        limite = int(limite[1])
        exigir(limite > 0 and getattr(self, 'limite_grade', limite) == limite, 'Limite da grade alterado ou ilimitado.')
        total = re.search(r'Qtde:\s*(\d+)\s*-', ler(a, l.caixa((360, 548, 1200, 581), horizontal='estender', vertical='baixo')))
        exigir(total and 0 < int(total[1]) < limite, 'Total ausente ou limite atingido.')
        self.limite_grade = limite
        return int(total[1])

    def recorte_f2(self, inicio, fim, total, codigo):
        a = self.tela()
        exigir(self.conferir_grade(a, inicio, fim) == total, 'Quantidade de movimentos mudou.')
        l = Layout.de(a)
        rodape = ler(a, l.rodape_f2)
        cod = re.search(r'Código:\s*(\d+)', rodape)
        exigir(
            cod and cod[1] == codigo and 'SAÍDA' in rodape
            and re.search(r'\b359\b', ler(a, l.caixa((15, 610, 465, 635), vertical='baixo'))),
            'Saída mudou durante a leitura.',
        )
        return a.crop(l.caixa((104, 634, 1074, 699), horizontal='estender', vertical='baixo'))

    def filtros(self, inicio, fim):
        exigir(datetime.strptime(inicio, '%d/%m/%Y') <= datetime.strptime(fim, '%d/%m/%Y'), 'Período invertido.')
        self.abrir()
        self.ativar()
        a = self.tela()
        l = Layout.de(a)
        for _ in range(5):
            if (
                'pesquisa' in ler(a, Layout.de(a).caixa((380, 110, 610, 157))).lower()
                or 'entrada' in ler(a, Layout.de(a).caixa((135, 108, 400, 155))).lower()
                or 'F2' in ler(a, l.caixa((0, 697, 120, 729), vertical='baixo'))
            ):
                break
            time.sleep(0.3)
            a = self.tela()
        if 'pesquisa' not in ler(a, Layout.de(a).caixa((380, 110, 610, 157))).lower() and 'entrada' not in ler(a, Layout.de(a).caixa((135, 108, 400, 155))).lower():
            exigir('F2' in ler(a, l.caixa((0, 697, 105, 729), vertical='baixo')), 'Aba Consulta não localizada.')
            self.clicar(l.esquerda(45), l.baixo(714))
        a = self.tela()
        l = Layout.de(a)
        exigir('Empresa' in ler(a, Layout.de(a).caixa((0, 107, 400, 158))) and 'Entrada' in ler(a, l.caixa((975, 152, 1200, 201), horizontal='direita')), 'Filtros não reconhecidos.')
        if 'FILIAL SC' not in ler(a, Layout.de(a).caixa((13, 129, 141, 153))):
            self.escolher(l.esquerda(133), l.topo(144), r'07\s*/\s*FILIAL SC')
            a = self.tela()
            exigir('FILIAL SC' in ler(a, Layout.de(a).caixa((13, 129, 141, 153))), 'Não foi possível confirmar a Empresa 07 / FILIAL SC.')
        if not self.todos(self.tela()):
            self.escolher(l.direita(1088), l.topo(189), r'(?:TODOS|\(TODOS\))')
        for x, data in [(149, inicio), (284, fim)]:
            box = l.caixa((x - 4, 130, x + 86, 155))
            atual = ler(self.tela(), box)
            exigir(re.fullmatch(r'\d\d/\d\d/\d{4}', atual), 'Data não reconhecida.')
            for dx, antes, depois in zip([49, 29, 11], atual.split('/')[::-1], data.split('/')[::-1]):
                if antes != depois:
                    a_chk = self.tela()
                    exigir('FILIAL SC' in ler(a_chk, Layout.de(a_chk).caixa((13, 129, 141, 153))), 'Empresa mudou antes de preencher a data.')
                    self.clicar(l.esquerda(x + dx), l.topo(143))
                    for n in depois:
                        self.tecla(ord(n))
                    self.tecla(9)
                    time.sleep(0.3)
            exigir(ler(self.tela(), box) == data, 'Confira as datas do filtro.')
            a_chk = self.tela()
            exigir('FILIAL SC' in ler(a_chk, Layout.de(a_chk).caixa((13, 129, 141, 153))), 'Empresa mudou após preencher a data.')
        a = self.tela()
        exigir('FILIAL SC' in ler(a, Layout.de(a).caixa((13, 129, 141, 153))) and self.todos(a) and 'Limite' in ler(a, l.caixa((0, 549, 230, 583), vertical='baixo')), 'Filtro de SC não confirmado.')
        self.clicar(l.esquerda(502), l.topo(144))
        self.tecla(13)
        time.sleep(3)
        for _ in range(8):
            try:
                return self.conferir_grade(self.tela(), inicio, fim)
            except ValueError:
                if self.parar:
                    raise
                time.sleep(0.5)
        return self.conferir_grade(self.tela(), inicio, fim)

    def entradas(self, grade, ler_f2, ler_f7, **opcoes):
        self.verificar(self.h)
        return selecionar(grade, ler_f2, ler_f7, **opcoes)

    def amostra_grade(self, inicio, fim, total):
        a = self.tela()
        exigir(self.conferir_grade(a, inicio, fim) == total, 'Quantidade de movimentos mudou.')
        l = Layout.de(a)
        recorte = a.crop(l.grade)
        linhas = c.positioned_lines(c.words(recorte))
        exigir(linhas, 'Nenhuma linha legível na grade visível.')
        texto = '\n'.join(f'[{cor_indicativa(recorte, linha)}] ' + ' '.join(w['text'] for w in linha) for linha in linhas)
        self.verificar(self.h)
        return ('Amostra parcial da grade; cores indicativas, conferir imagem.\n'
                f'Total informado pelo Vendas: {total}\n{texto}', recorte)

    def amostra_aba(self, inicio, fim, total, codigo, aba):
        exigir(aba in ('F2', 'F7', 'F8', 'F4'), 'Aba de consulta não autorizada.')
        if aba == 'F2':
            exigir(re.fullmatch(r'[0-9]+', codigo), 'Código do movimento inválido.')
            recorte = self.recorte_f2(inicio, fim, total, codigo)
        else:
            esperado = numero_faturamento(codigo)
            exigir(esperado, 'Informe o número da coluna Faturamento da grade.')
            a = self.tela()
            box_titulo = (0, 0, 820, 32)
            titulo = normalizar(ler(a, box_titulo))
            exigir(
                'GERENCIADOR DE FATURAMENTOS' in titulo
                and 'FILIAL SC' in titulo
                and faturamento_detalhe(a) == esperado,
                'Faturamento ou filial do detalhe não confirmado.',
            )
            box_col = Layout.de(a).caixa((0, 210, 1260, 245), horizontal='estender')
            colunas = normalizar(ler(a, box_col))
            exigidas = {
                'F4': ('ITEM', 'CODIGO', 'DESCRICAO', r'[QO]UANTIDADE'),
                'F7': ('SEQUENCIA', r'\bVENDEDOR\b', 'COMISSAO'),
                'F8': ('CODIGO', 'DATA', 'PEDIDO'),
            }
            exigir(all(re.search(m, colunas) for m in exigidas[aba]), 'Aba aberta não corresponde à consulta solicitada.')
            recorte = a
        texto = ler(recorte)
        self.verificar(self.h)
        return (f'Amostra para revisão de {aba}, movimento {codigo}. '
                'Confirme a aba, todos os campos e eventual rolagem.\n' + texto, recorte)

    def compras(self):
        self.abrir(True)
        a = self.tela()
        exigir('PEDIDOS' in normalizar(ler(a, Layout.de(a).caixa((0, 60, 400, 114)))) and 'FORNECEDOR' in normalizar(ler(a, Layout.de(a).caixa((0, 110, 550, 310)))), 'Lista de compras não confirmada.')
        if a.getpixel((Layout.de(a).esquerda(25), Layout.de(a).topo(100)))[0] >= 130:
            self.clicar(Layout.de(a).esquerda(60), Layout.de(a).topo(100))
            time.sleep(0.6)
        if 'Situa' not in ler(self.tela(), Layout.de(a).caixa((0, 108, 260, 164))):
            self.clicar(Layout.de(a).esquerda(875), Layout.de(a).topo(98), restaurar_cursor=True)
            time.sleep(0.5)

    def pedido(self, n):
        a = self.tela()
        exigir(
            'Pedidos de Compra' in self.titulo()
            and a.getpixel((Layout.de(a).esquerda(25), Layout.de(a).topo(100)))[0] < 130
            and 'Situa' in ler(a, Layout.de(a).caixa((0, 108, 260, 164)))
            and 'Fornecedor' in ler(a, Layout.de(a).caixa((0, 245, 720, 277)))
            and re.fullmatch(r'\d{3,9}', n),
            'Pesquisa de pedidos não confirmada.',
        )
        self.clicar(Layout.de(a).esquerda(355), Layout.de(a).topo(98))
        for _ in range(12):
            self.tecla(8)
        for k in n:
            self.tecla(ord(k))
        time.sleep(0.3)
        exigir('Pedidos de Compra' in self.titulo(), 'Pesquisa interrompida.')
        self.tecla(13)
        time.sleep(1.25)
        a = self.tela()
        lista = ler(a, Layout.de(a).caixa((0, 245, 924, 330)))
        if not re.search(r'\b' + n + r'\b', lista) or not re.search(r'Qtde:\s*1\s*-', ler(a, Layout.de(a).caixa((1100, 614, 1287, 638), horizontal='direita', vertical='baixo'))):
            return 'Sem resultado único confirmado', None
        obs = a.crop(Layout.de(a).observacoes_compra)
        return ler(obs, (115, 3, 890, 42)) + '  ' + ler(obs, (115, 43, 890, 80)), obs
