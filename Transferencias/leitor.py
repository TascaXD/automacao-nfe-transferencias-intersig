"""Consulta passiva. Nenhum comando é enviado ao Vendas."""
import re
import unicodedata
import tkinter as tk
from tkinter import ttk, messagebox
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

try:
    from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageTk
    import captura as win
    from sessao import identificar_vendas
except ImportError:
    messagebox.showerror("Transferências", "Confira a instalação do Pillow e os módulos do leitor.")
    raise


def janela():
    processo = identificar_vendas()
    candidatas = [h for h in win.enum(0) if win.pid(h) == processo
                  and win.u.IsWindowVisible(h)
                  and win.info(h)[1].lower().startswith('intersig vendas')]
    if len(candidatas) != 1 or win.u.IsIconic(candidatas[0]) or not win.u.IsWindowEnabled(candidatas[0]):
        raise ValueError("Deixe uma janela do Vendas aberta, sem minimizar e sem diálogos.")
    h = candidatas[0]
    titulo = win.info(h)[1].lower()
    if not any(x in titulo for x in ('gerenciador de faturamentos', 'pedidos de compra')):
        raise ValueError("Abra o Gerenciador em F8 ou Orçamentos/Pedidos de Compra.")
    return h, titulo


def texto(linha):
    return ' '.join(w['text'] for w in linha)


def normal(linha):
    return unicodedata.normalize('NFD', texto(linha)).encode('ascii', 'ignore').decode().lower()


def unico(seq):
    itens = list(seq)
    if len(itens) != 1:
        raise ValueError("Tela ambígua. Confira F8 ou filtre um único pedido de compra com observações.")
    return itens[0]


def pos(w):
    return int(w['x']/2), int(w['y']/2)


def analisar(img):
    linhas = win.positioned_lines(win.words(img))
    topo = ' '.join(normal(l) for l in linhas[:3])
    if 'intersig vendas' not in topo:
        raise ValueError("Janela não reconhecida.")
    if 'gerenciador de faturamentos' in topo:
        cab = unico(l for l in linhas if 'data pedido' in normal(l) and 'ident' in normal(l))
        entrada = unico(l for l in linhas if 'faturamento:' in normal(l) and 'filial sc' in normal(l))
        fat = re.search(r'\bF-\d+\b', texto(entrada))
        x, y = pos(cab[0])
        fim = pos(cab[1])[0]
        if not fat or not 68 <= fim-x <= 82:
            raise ValueError("Confira a filial SC, o faturamento e a largura da coluna Código.")
        # Primeira célula no layout padrão. Remover a seleção laranja antes do OCR.
        cel = img.crop((x-1, y+17, fim-3, y+31)).getchannel('R')
        base = Image.new('RGB', (220, 45), 'white')
        base.paste(cel.convert('RGB'), (65, 12))
        ImageDraw.Draw(base).text((5, 11), 'Pedido', font=ImageFont.truetype('arial.ttf', 13), fill='black')
        leitura = texto(win.words(base.resize((660, 135))))
        codigo = re.fullmatch(r'pedido\s+(\d{3,10})', leitura, re.I)
        return 'F8', codigo[1] if codigo else '', fat[0], img.crop((0, y-5, min(860,img.width), y+100))
    if 'de compra' not in topo:
        raise ValueError("Abra a aba F8 em SC ou um pedido de compra.")
    cab = unico(l for l in linhas if 'empresa' in normal(l) and 'fornecedor' in normal(l) and 'data' in normal(l))
    y = pos(cab[0])[1]
    registros = [l for l in linhas if pos(l[0])[1] > y and re.search(r'\b\d{2}/\d{2}/\d{4}\b', texto(l))]
    linha = unico(l for l in registros if pos(l[0])[1] < img.height*.8)
    codigo = unico(w['text'] for w in linha if 65 <= pos(w)[0] <= 110 and re.fullmatch(r'\d{3,10}', w['text']))
    labels = [w for l in linhas for w in l if pos(w)[1] > img.height*.65 and normal([w]).startswith('observa')]
    if len(labels) != 2:
        raise ValueError("Exiba as duas observações pela lâmpada.")
    x, y = pos(labels[0])
    altura = pos(labels[1])[1]-y
    if not 28 <= altura <= 38:
        raise ValueError("Layout de observações não reconhecido.")
    obs = []
    for w in labels:
        t = pos(w)[1]
        campo = img.crop((x+86, t-2, img.width-8, t+altura-6))
        obs.append(texto(win.words(ImageOps.expand(campo, 10, 'white'))) or 'sem leitura • confira a imagem')
    return 'Compra', codigo, '  |  '.join(obs), img.crop((x-6, y-6, img.width, y+2*altura))


def consultar():
    h, titulo = janela()
    img = win.capture(h)
    if janela() != (h, titulo):
        raise ValueError("A janela mudou durante a captura. Repita a consulta.")
    return analisar(img)


def comparar(a, b):
    if not a or not b:
        return "Vínculo pendente."
    return "Códigos coincidem. Confira as imagens." if a == b else "Pedidos diferentes. Não vincular."


def abrir():
    root = tk.Tk()
    root.title("Transferências  /  Consulta passiva do Intersig")
    root.geometry("930x540")
    pool = ThreadPoolExecutor(1)
    dados = {}
    ttk.Label(root, text="1. Abra F8 em SC e leia a tela.   2. Filtre só esse pedido de compra, abra a lâmpada e leia novamente.",
              font=('Segoe UI', 11)).pack(pady=14)
    estado = ttk.Label(root, text="Amostra da primeira linha visível. Confira o código e o destino antes de usar.")
    estado.pack()
    quadros = {}
    for tipo in ['F8', 'Compra']:
        caixa = ttk.LabelFrame(root, text=tipo, padding=6)
        caixa.pack(fill='x', padx=18, pady=8)
        legenda = ttk.Label(caixa, text='Aguardando leitura', wraplength=860)
        legenda.pack(anchor='w')
        imagem = ttk.Label(caixa)
        imagem.pack(anchor='w')
        quadros[tipo] = legenda, imagem

    def limpar():
        dados.clear()
        for legenda, imagem in quadros.values():
            legenda.configure(text='Aguardando leitura')
            imagem.configure(image='')
            imagem.foto = None

    def concluir(futuro, hora):
        if not futuro.done():
            root.after(100, concluir, futuro, hora)
            return
        botao.configure(state='normal')
        try:
            tipo, codigo, detalhe, recorte = futuro.result()
            if tipo == 'F8':
                limpar()
            dados[tipo] = codigo
            legenda, imagem = quadros[tipo]
            legenda.configure(text=f"{hora}   Pedido sugerido pelo OCR  {codigo or 'ilegível'}     {detalhe}")
            recorte.thumbnail((855, 112))
            imagem.foto = ImageTk.PhotoImage(recorte)
            imagem.configure(image=imagem.foto)
            estado.configure(text=comparar(dados.get('F8'), dados.get('Compra')) + '   Se faltar destino, confirme com a compradora.')
        except Exception as erro:
            limpar()
            estado.configure(text=str(erro) if isinstance(erro, ValueError) else 'Falha na captura ou OCR. Confira a sessão e as bibliotecas do Windows.')

    def ler():
        botao.configure(state='disabled')
        estado.configure(text='Lendo a janela aberta…')
        concluir(pool.submit(consultar), datetime.now().strftime('%H:%M:%S'))

    botao = ttk.Button(root, text="Ler tela aberta", command=ler)
    botao.pack(pady=8)
    root.mainloop()
    pool.shutdown(wait=False)


if __name__ == '__main__':
    abrir()
