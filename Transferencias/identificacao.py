"""Conferência assistida de SC para Matriz no Vendas remoto."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Event
import tkinter as tk
from tkinter import ttk, messagebox

from PIL import ImageTk
from remoto import Remoto
from solicitacoes import CompraConfirmada, consolidar, formatar, quantidade, validar_sku
from solicitacoes_ui import abrir as abrir_solicitacoes


def abrir():
    root = tk.Tk()
    root.title('Transferências SC → Matriz | Identificação assistida')
    root.geometry('1080x750')
    root.minsize(860, 600)
    pool = ThreadPoolExecutor(max_workers=1)
    remoto = None
    total = None
    periodo = None
    compras = {}
    em_consulta = False
    interrupcao = Event()

    faixa = ttk.Frame(root, padding=10)
    faixa.pack(fill='x')
    hoje = date.today()
    inicio = tk.StringVar(value=hoje.replace(day=1).strftime('%d/%m/%Y'))
    fim = tk.StringVar(value=hoje.strftime('%d/%m/%Y'))
    for rotulo, var in [('Início', inicio), ('Fim', fim)]:
        ttk.Label(faixa, text=rotulo).pack(side='left', padx=4)
        ttk.Entry(faixa, textvariable=var, width=12).pack(side='left')
    estado = tk.StringVar(value='Abra o Vendas remoto na filial SC. Consulta assistida, sem gravação no ERP.')
    ttk.Label(root, textvariable=estado, wraplength=1000, padding=8).pack(fill='x')

    controles = ttk.Frame(root, padding=8)
    controles.pack(fill='x')
    codigo = tk.StringVar()
    aba = tk.StringVar(value='F2')
    ttk.Label(controles, text='Código (F2) ou Faturamento (F4/F7/F8)').pack(side='left')
    ttk.Entry(controles, textvariable=codigo, width=12).pack(side='left', padx=5)
    ttk.Combobox(controles, textvariable=aba, values=('F2', 'F7', 'F8', 'F4'), state='readonly', width=5).pack(side='left')
    texto = tk.Text(root, height=8, wrap='word', state='disabled')
    texto.pack(fill='both', expand=True, padx=10)
    imagem = ttk.Label(root)
    imagem.pack(pady=4)

    def limpar_amostra():
        texto.configure(state='normal')
        texto.delete('1.0', 'end')
        texto.configure(state='disabled')
        imagem.configure(image='')
        imagem.foto = None

    def consulta(funcao, concluir):
        nonlocal em_consulta
        if em_consulta:
            return
        em_consulta = True
        interrupcao.clear()
        limpar_amostra()
        estado.set('Consultando Vendas remoto…')
        for botao in botoes:
            botao.configure(state='disabled')
        parar.configure(state='normal')
        futuro = pool.submit(funcao)

        def verificar():
            nonlocal em_consulta
            if not futuro.done():
                root.after(100, verificar)
                return
            em_consulta = False
            parar.configure(state='disabled')
            for botao in botoes:
                botao.configure(state='normal')
            try:
                if interrupcao.is_set():
                    estado.set('Consulta interrompida.')
                    return
                concluir(futuro.result())
            except Exception as erro:
                limpar_amostra()
                estado.set(f'Consulta incompleta: {erro}')

        root.after(100, verificar)

    def exibir(amostra):
        descricao, recorte = amostra
        texto.configure(state='normal')
        texto.insert('1.0', descricao)
        texto.configure(state='disabled')
        recorte.thumbnail((1030, 270))
        imagem.foto = ImageTk.PhotoImage(recorte)
        imagem.configure(image=imagem.foto)
        estado.set('Amostra para revisão. Confira a grade e os registros no Vendas; identificação automática ainda incompleta.')

    def filtrar():
        nonlocal remoto, total, periodo
        total = None
        periodo = (inicio.get(), fim.get())

        def trabalho():
            nonlocal remoto
            remoto = Remoto()
            if interrupcao.is_set():
                return None
            quantidade = remoto.filtros(*periodo)
            return quantidade, remoto.amostra_grade(*periodo, quantidade)

        def pronto(resultado):
            nonlocal total
            total, amostra = resultado
            exibir(amostra)

        consulta(trabalho, pronto)

    def ler_aba():
        if total is None or periodo != (inicio.get(), fim.get()):
            estado.set('Consulte a grade com o período atual primeiro.')
            return
        registro, tipo = codigo.get().strip(), aba.get()
        consulta(lambda: remoto.amostra_aba(*periodo, total, registro, tipo), exibir)

    def ler_grade():
        if total is None or periodo != (inicio.get(), fim.get()):
            estado.set('Consulte a grade com o período atual primeiro.')
            return
        consulta(lambda: remoto.amostra_grade(*periodo, total), exibir)

    def interromper():
        interrupcao.set()
        if remoto is not None:
            remoto.parar = True
        estado.set('Interrompendo consulta…')

    buscar = ttk.Button(faixa, text='Consultar grade', command=filtrar)
    buscar.pack(side='left', padx=8)
    parar = ttk.Button(faixa, text='Interromper', command=interromper, state='disabled')
    parar.pack(side='left')
    ler = ttk.Button(controles, text='Ler aba aberta', command=ler_aba)
    ler.pack(side='left', padx=6)
    grade = ttk.Button(controles, text='Ler página visível', command=ler_grade)
    grade.pack(side='left', padx=6)
    botoes = (buscar, ler, grade)

    itens = ttk.LabelFrame(root, text='Compras conferidas pelo operador nesta sessão', padding=8)
    itens.pack(fill='x', padx=10, pady=8)
    entrada = ttk.Frame(itens)
    entrada.pack(fill='x')
    campos = {}
    for rotulo, largura in [('Referência NF/item', 21), ('SKU', 12), ('Recebido', 10), ('Já transferido', 12)]:
        ttk.Label(entrada, text=rotulo).pack(side='left', padx=(5, 2))
        var = tk.StringVar(value='0' if rotulo == 'Já transferido' else '')
        ttk.Entry(entrada, textvariable=var, width=largura).pack(side='left')
        campos[rotulo] = var

    lista = ttk.Treeview(itens, columns=('ref', 'sku', 'recebido', 'transferido'), show='headings', height=3)
    for coluna, titulo in zip(lista['columns'], campos):
        lista.heading(coluna, text=titulo)
        lista.column(coluna, width=150)
    lista.pack(fill='x', pady=4)

    def atualizar_itens():
        lista.delete(*lista.get_children())
        for item in compras.values():
            lista.insert('', 'end', values=(item.referencia, item.sku, formatar(item.recebido), formatar(item.transferido)))

    def retirar():
        selecionados = lista.selection()
        if selecionados and messagebox.askyesno('Retirar', 'Retirar os itens selecionados da conferência desta sessão?', parent=root):
            for linha in selecionados:
                compras.pop(str(lista.set(linha, 'ref')), None)
            atualizar_itens()

    def adicionar():
        referencia, sku, recebido, transferido = (v.get().strip() for v in campos.values())
        try:
            if not referencia or not sku:
                raise ValueError('Informe a nota, o item e o SKU interno.')
            if not messagebox.askyesno('Compra conferida', 'Você conferiu destino Matriz, SKU, quantidade e transferências anteriores deste item?', parent=root):
                return
            item = CompraConfirmada(validar_sku(sku), quantidade(recebido), quantidade(transferido, permitir_zero=True), referencia)
            consolidar([item], [])
            if referencia in compras and not messagebox.askyesno('Atualizar item', 'A referência já existe. Substituir a quantidade anterior?', parent=root):
                return
            compras[referencia] = item
            atualizar_itens()
            estado.set(f'{len(compras)} item(ns) conferido(s) manualmente. Abra a lista consolidada para revisar.')
        except (ValueError, TypeError) as erro:
            messagebox.showerror('Confira os dados', str(erro), parent=root)

    ttk.Button(entrada, text='Incluir', command=adicionar).pack(side='left', padx=5)
    ttk.Button(itens, text='Retirar selecionados', command=retirar).pack(anchor='e')
    ttk.Button(root, text='Solicitações manuais e lista consolidada',
               command=lambda: abrir_solicitacoes(root, compras=lambda: tuple(compras.values()))).pack(pady=8)

    def fechar():
        if em_consulta:
            interromper()
            estado.set('Aguarde a interrupção antes de fechar.')
            return
        pool.shutdown(wait=False)
        root.destroy()

    root.protocol('WM_DELETE_WINDOW', fechar)
    root.mainloop()


if __name__ == '__main__':
    abrir()
