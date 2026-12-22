"""Consulta assistida do RemoteApp no layout SC. Somente filtros e navegação."""
import re
import time
from collections import Counter
from PIL import Image, ImageOps
from datetime import datetime
from triagem import selecionar, normalizar
import captura as c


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
    candidatos=set()
    cabecalho_reconhecido=False
    for caixa in ((0,100,570,153),(0,105,820,160)):
        texto=normalizar(ler(a,caixa))
        cabecalho_reconhecido |= 'FILIAL SC' in texto and 'FATURAMENTO' in texto
        fat=re.search(r'FATURAMENTO\s*:\s*F[- ]?(\d{9})(?!\d)',texto)
        if fat and 'FILIAL SC' in texto:
            candidatos.add(numero_faturamento(fat[1]))
    if cabecalho_reconhecido and isinstance(a,Image.Image):
        # No layout real, a leitura da linha inteira troca zeros por letras.
        # O campo ampliado permite confirmar o número sem substituir caracteres.
        votos=Counter()
        for caixa, escala in (((270,110,356,143),3),((276,115,354,139),4)):
            recorte=a.crop(caixa)
            for im in (recorte,ImageOps.autocontrast(recorte.convert('L')),
                       ImageOps.autocontrast(recorte.getchannel('R'))):
                im=ImageOps.expand(im.resize((im.width*escala,im.height*escala)),12,'white')
                texto=ler(im).strip()
                # O rótulo FATURAMENTO e a filial já foram confirmados.
                # A fonte pode trocar o prefixo F pelo desenho da borda;
                # o número em si precisa ter os nove dígitos coincidentes.
                m=re.fullmatch(r'(?:[FE*][- ]?)?(\d{9})',texto,re.I)
                if m:
                    votos[numero_faturamento(m[1])]+=1
        if len(votos)==1 and next(iter(votos.values()))>=2:
            numero=next(iter(votos))
            if not candidatos or candidatos=={numero}:
                return numero
            return None
        if votos and (len(votos)>1 or set(votos)!=candidatos):
            return None
    return next(iter(candidatos)) if len(candidatos)==1 else None


def cor_indicativa(imagem, linha):
    """Estima a cor de fundo da linha OCR; seleção e mistura ficam indefinidas."""
    y = int(sum((w['y'] + w['h'] / 2) / 2 for w in linha) / len(linha))
    candidatos = Counter()
    # A grade real tem texto antialiasado e uma faixa branca à direita.
    # Linhas horizontais próximas às bordas revelam melhor o fundo da célula.
    for yy in range(max(0, y - 7), min(imagem.height, y + 8), 2):
        contagem = Counter()
        for x in range(0, int(imagem.width * .85), 3):
            r, g, b = imagem.getpixel((x, yy))[:3]
            if min(r, g, b) >= 245:
                contagem['branca'] += 1
            elif g > r + 18 and g > b + 12:
                contagem['verde'] += 1
            elif b > g + 20 and r >= g - 15 and abs(r-b) < 100:
                contagem['roxa'] += 1
            else:
                contagem['indefinida'] += 1
        if contagem:
            cor, n = contagem.most_common(1)[0]
            if cor != 'indefinida' and n / sum(contagem.values()) >= .75:
                candidatos[cor] += 1
    if len(candidatos) == 1:
        cor, n = candidatos.most_common(1)[0]
        if n >= 2:
            return cor
    return 'indefinida'


class Remoto:
    def __init__(self):
        candidatas = [w for w in c.enum(0) if c.u.IsWindowVisible(w)
                      and c.info(w)[0] == 'RAIL_WINDOW' and c.info(w)[1].startswith('INTERSIG Vendas')]
        exigir(candidatas, 'Abra o Vendas remoto na filial SC para consultar.')
        self.h = unico(candidatas)
        self.pid = c.pid(self.h)
        self.parar = False
        self.tela()

    def outras(self):
        return [w for w in c.enum(0) if w != self.h and c.pid(w) == self.pid and c.u.IsWindowVisible(w)]

    @staticmethod
    def dica_limite(w):
        classe, titulo = c.info(w)
        r = c.rect(w)
        # Dica passiva observada na grade. Não tratar diálogos e menus como dica.
        return (classe == 'RAIL_WINDOW' and r.right-r.left <= 260 and r.bottom-r.top <= 100
                and bool(re.fullmatch(r'Pressione \[ENTER\] para atualizar a tela\s+'
                                      r'\(Deixar 0 \(zero\) para ilimitado\)(?: \([^)]*\))?',titulo)))

    def verificar(self, w):
        exigir(not self.parar, 'Consulta interrompida.')
        outras=self.outras()
        if w==self.h and outras and all(self.dica_limite(j) for j in outras):
            # Aguarde a dica transitória desaparecer; não envie teclas enquanto
            # uma janela secundária estiver visível.
            for _ in range(10):
                time.sleep(.3)
                exigir(not self.parar,'Consulta interrompida.')
                outras=self.outras()
                if not outras or not all(self.dica_limite(j) for j in outras):
                    break
        exigir(c.u.IsWindowVisible(self.h) and not c.u.IsIconic(self.h)
               and c.pid(self.h) == self.pid and c.info(self.h)[1].startswith('INTERSIG Vendas')
               and outras == ([] if w == self.h else [w]), 'Sessão mudou ou há diálogo aberto.')
        r = c.rect(self.h)
        exigir((r.right-r.left, r.bottom-r.top) == (1301,769), 'Use o tamanho homologado de 1301 × 769 do Vendas remoto.')

    def tela(self):
        self.verificar(self.h)
        return c.capture(self.h)

    def clicar(self, x, y, w=None):
        w = w or self.h
        self.verificar(w)
        for m, b in [(512,0),(513,1),(514,0)]:
            exigir(c.u.PostMessageW(w,m,b,x+y*65536), 'Falha de navegação.')
            time.sleep(.07)
        time.sleep(.42)

    def tecla(self, k):
        self.verificar(self.h)
        exigir(k in [8,9,13,36,38,40] or 48 <= k <= 57, 'Tecla indisponível.')
        codigo = c.u.MapVirtualKeyW(k,0)*65536+1
        for m,v in [(256,codigo),(257,codigo|0xc0000000)]:
            exigir(c.u.PostMessageW(self.h,m,k,v), 'Falha na consulta.')
            time.sleep(.055)

    def ativar(self):
        self.verificar(self.h)
        if c.u.GetForegroundWindow() != self.h:
            # Menus do RemoteApp não abrem por mensagem quando outra janela
            # está em primeiro plano; a consulta acionada pelo operador ativa o Vendas.
            c.u.ShowWindowAsync(self.h,9)
            c.u.SetForegroundWindow(self.h)
            for _ in range(5):
                if c.u.GetForegroundWindow() == self.h:
                    break
                time.sleep(.2)
            exigir(c.u.GetForegroundWindow() == self.h,
                   'Coloque o Vendas remoto em primeiro plano para abrir a consulta.')

    def escolher(self,x,y,opcao):
        self.ativar()
        self.clicar(x,y)
        janelas = self.outras()
        for _ in range(5):
            if janelas:
                break
            time.sleep(.2)
            janelas = self.outras()
        w = unico(janelas)
        a = c.capture(w)
        exigir(a.width < 480 and a.height < 500, 'Menu inesperado.')
        linha = unico(l for l in c.positioned_lines(c.words(a))
                      if re.fullmatch(opcao, ' '.join(i['text'] for i in l), re.I))
        self.clicar(45,int(linha[0]['y']/2)+4,w)
        time.sleep(.6)

    def titulo(self):
        a = self.tela()
        t = ler(a,(0,0,820,32))
        exigir('INTERSIG Vendas' in t and 'FILIAL SC' in t, 'Confirme a filial SC.')
        return t

    def abrir(self,compra=False):
        t = self.titulo()
        alvo = 'Pedidos de Compra' if compra else 'Gerenciador de faturamentos'
        if alvo not in t:
            exigir(t.endswith('FILIAL SC') or 'Gerenciador de faturamentos' in t or 'Pedidos de Compra' in t,
                   'Deixe o Vendas na tela inicial ou em consulta.')
            nome = 'Compra' if compra else 'Faturamento'
            w = unico(i for i in c.words(self.tela().crop((0,30,750,54))) if i['text']==nome)
            self.escolher(int(w['x']/2+w['width']/4),41,
                          r'Orçamentos/Pedidos\.+' if compra else r'Gerenciador de faturamentos?\.+')
        for _ in range(10):
            if alvo in self.titulo():
                return
            time.sleep(.35)
        raise ValueError('Não foi possível confirmar a consulta solicitada.')

    @staticmethod
    def todos(a):
        return ler(a,(996,177,1097,198)) in ('TODOS', '(TODOS)')

    def conferir_grade(self,a,inicio,fim):
        campo_limite=ler(a,(0,549,250,583))
        limite=re.search(r'Limite de Registros\s*:?\s*(\d+)\b',campo_limite,re.I)
        exigir('Gerenciador de faturamentos' in ler(a,(0,0,820,32))
               and re.fullmatch(r'\(?07\s*[/|]\s*FILIAL SC\)?', ler(a,(13,129,141,153)))
               and self.todos(a)
               and ler(a,(145,130,235,155)) == inicio
               and ler(a,(280,130,370,155)) == fim
               and limite, 'Tela, período, limite ou filtros alterados.')
        limite=int(limite[1])
        exigir(limite>0 and getattr(self,'limite_grade',limite)==limite,
               'Limite da grade alterado ou ilimitado.')
        total = re.search(r'Qtde:\s*(\d+)\s*-',ler(a,(360,548,1200,581)))
        exigir(total and 0 < int(total[1]) < limite, 'Total ausente ou limite atingido.')
        self.limite_grade=limite
        return int(total[1])

    def recorte_f2(self,inicio,fim,total,codigo):
        a = self.tela()
        exigir(self.conferir_grade(a,inicio,fim) == total, 'Quantidade de movimentos mudou.')
        rodape = ler(a,(960,604,1275,655))
        cod = re.search(r'Código:\s*(\d+)',rodape)
        exigir(cod and cod[1] == codigo and 'SAÍDA' in rodape
               and re.search(r'\b359\b', ler(a,(15,610,465,635))), 'Saída mudou durante a leitura.')
        return a.crop((104,634,1074,699))

    def filtros(self,inicio,fim):
        exigir(datetime.strptime(inicio, '%d/%m/%Y') <= datetime.strptime(fim, '%d/%m/%Y'),
               'Período invertido.')
        self.abrir()
        self.ativar()
        a = self.tela()
        for _ in range(5):
            if ('pesquisa' in ler(a,(380,110,610,157)).lower()
                    or 'entrada' in ler(a,(135,108,400,155)).lower()
                    or 'F2' in ler(a,(0,697,105,729))):
                break
            time.sleep(.3)
            a = self.tela()
        if 'pesquisa' not in ler(a,(380,110,610,157)).lower() and 'entrada' not in ler(a,(135,108,400,155)).lower():
            exigir('F2' in ler(a,(0,697,105,729)), 'Aba Consulta não localizada.')
            self.clicar(45,714)
        a = self.tela()
        exigir('Empresa' in ler(a,(0,107,400,158)) and 'Entrada' in ler(a,(975,152,1200,201)),
               'Filtros não reconhecidos.')
        if 'FILIAL SC' not in ler(a,(13,129,141,153)):
            self.escolher(133,144,r'07\s*/\s*FILIAL SC')
        if not self.todos(self.tela()):
            self.escolher(1088,189,r'(?:TODOS|\(TODOS\))')
        for x,data in [(149,inicio),(284,fim)]:
            box = (x-4,130,x+86,155)
            atual = ler(self.tela(),box)
            exigir(re.fullmatch(r'\d\d/\d\d/\d{4}',atual), 'Data não reconhecida.')
            for dx,antes,depois in zip([56,29,9],atual.split('/')[::-1],data.split('/')[::-1]):
                if antes != depois:
                    self.clicar(x+dx,143)
                    for n in depois:
                        self.tecla(ord(n))
                    self.tecla(9)
                    time.sleep(.3)
            exigir(ler(self.tela(),box) == data,'Confira as datas do filtro.')
        a = self.tela()
        exigir('FILIAL SC' in ler(a,(13,129,141,153)) and self.todos(a)
               and 'Limite' in ler(a,(0,549,230,583)), 'Filtro de SC não confirmado.')
        self.clicar(502,144)
        self.tecla(13)
        time.sleep(3)
        return self.conferir_grade(self.tela(),inicio,fim)

    def entradas(self, grade, ler_f2, ler_f7, **opcoes):
        self.verificar(self.h)
        return selecionar(grade, ler_f2, ler_f7, **opcoes)

    def amostra_grade(self, inicio, fim, total):
        """Recorte da página visível; nunca confirma a grade inteira ou a ordenação."""
        a = self.tela()
        exigir(self.conferir_grade(a, inicio, fim) == total,
               'Quantidade de movimentos mudou.')
        recorte = a.crop((0, 200, a.width, 548))
        linhas = c.positioned_lines(c.words(recorte))
        exigir(linhas, 'Nenhuma linha legível na grade visível.')
        texto = '\n'.join(f'[{cor_indicativa(recorte, linha)}] ' +
                          ' '.join(w['text'] for w in linha) for linha in linhas)
        self.verificar(self.h)
        return ('Amostra parcial da grade; cores indicativas, conferir imagem.\n'
                f'Total informado pelo Vendas: {total}\n{texto}', recorte)

    def amostra_aba(self, inicio, fim, total, codigo, aba):
        """Lê a aba já aberta para revisão; não troca registros nem presume leitura completa."""
        exigir(aba in ('F2', 'F7', 'F8', 'F4'), 'Aba de consulta não autorizada.')
        if aba == 'F2':
            exigir(re.fullmatch(r'[0-9]+', codigo), 'Código do movimento inválido.')
            recorte = self.recorte_f2(inicio, fim, total, codigo)
        else:
            esperado = numero_faturamento(codigo)
            exigir(esperado, 'Informe o número da coluna Faturamento da grade.')
            a = self.tela()
            titulo = normalizar(ler(a,(0,0,820,32)))
            exigir('GERENCIADOR DE FATURAMENTOS' in titulo and 'FILIAL SC' in titulo
                   and faturamento_detalhe(a) == esperado,
                   'Faturamento ou filial do detalhe não confirmado.')
            colunas = normalizar(ler(a,(0,210,1260,245)))
            exigidas = {'F4': ('ITEM','CODIGO','DESCRICAO',r'[QO]UANTIDADE'),
                        'F7': ('SEQUENCIA',r'\bVENDEDOR\b','COMISSAO'), 'F8': ('CODIGO','DATA','PEDIDO')}
            exigir(all(re.search(m,colunas) for m in exigidas[aba]), 'Aba aberta não corresponde à consulta solicitada.')
            # Os filtros e o código interno de F2 desaparecem nestas abas.
            # O identificador F da grade vincula a amostra; o operador confirma
            # tipo, período, campos e rolagem antes de utilizar os dados.
            recorte = a
        texto = ler(recorte)
        self.verificar(self.h)
        return (f'Amostra para revisão de {aba}, movimento {codigo}. '
                'Confirme a aba, todos os campos e eventual rolagem.\n' + texto, recorte)

    def compras(self):
        self.abrir(True)
        a = self.tela()
        exigir('PEDIDOS' in normalizar(ler(a,(0,60,400,114))) and 'FORNECEDOR' in normalizar(ler(a,(0,110,550,310))),
               'Lista de compras não confirmada.')
        if a.getpixel((25,100))[0] >= 130:
            self.clicar(60,100)
            time.sleep(.6)
        if 'Situa' not in ler(self.tela(),(0,108,260,164)):
            self.clicar(875,98)
            time.sleep(.5)

    def pedido(self,n):
        a = self.tela()
        exigir('Pedidos de Compra' in self.titulo() and a.getpixel((25,100))[0]<130
               and 'Situa' in ler(a,(0,108,260,164)) and 'Fornecedor' in ler(a,(0,245,720,277))
               and re.fullmatch(r'\d{3,9}',n),'Pesquisa de pedidos não confirmada.')
        self.clicar(355,98)
        for _ in range(10):
            self.tecla(8)
        for k in n:
            self.tecla(ord(k))
        time.sleep(.3)
        exigir('Pedidos de Compra' in self.titulo(), 'Pesquisa interrompida.')
        self.tecla(13)
        time.sleep(1.25)
        a = self.tela()
        lista = ler(a,(0,245,924,330))
        if not re.search(r'\b'+n+r'\b',lista) or not re.search(r'Qtde:\s*1\s*-',ler(a,(1100,614,1287,638))):
            return 'Sem resultado único confirmado', None
        obs = a.crop((385,638,1280,723))
        return ler(obs,(115,3,890,42))+'  '+ler(obs,(115,43,890,80)), obs
