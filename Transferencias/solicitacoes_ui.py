"""Lista de solicitações e prévia consolidada para a Matriz."""
import sqlite3
import tkinter as tk
from tkinter import messagebox, ttk

from solicitacoes import Solicitacoes, consolidar, formatar


def abrir(parent=None, compras=(), banco=None, aviso=None):
    """Abre a lista; compras pode ser uma sequência ou função que devolve compras confirmadas."""
    root = tk.Toplevel(parent) if parent is not None else tk.Tk()
    root.title('Transferências SC → Matriz | Solicitações manuais')
    root.geometry('960x640')
    root.minsize(790, 550)
    try:
        banco = Solicitacoes() if banco is None else banco
    except (OSError, sqlite3.Error, KeyError) as erro:
        messagebox.showerror('Solicitações', f'Não foi possível abrir a lista local: {erro}', parent=root)
        root.destroy()
        return

    container = ttk.Frame(root, padding=12)
    container.pack(fill='both', expand=True)
    formulario = ttk.LabelFrame(container, text='Solicitação manual', padding=8)
    formulario.pack(fill='x')
    campos = [tk.StringVar(root) for _ in range(3)]
    for coluna, (rotulo, largura, campo) in enumerate(zip(
            ('SKU', 'Quantidade', 'Observação'), (16, 14, 55), campos)):
        ttk.Label(formulario, text=rotulo).grid(row=0, column=coluna, sticky='w', padx=4)
        ttk.Entry(formulario, textvariable=campo, width=largura).grid(
            row=1, column=coluna, sticky='ew', padx=4, pady=4)
    formulario.columnconfigure(2, weight=1)

    def tabela(parent, colunas):
        quadro = ttk.Frame(parent)
        quadro.pack(fill='both', expand=True)
        arvore = ttk.Treeview(quadro, columns=[coluna[0] for coluna in colunas],
                             show='headings', selectmode='browse', height=6)
        for coluna, titulo, largura in colunas:
            arvore.heading(coluna, text=titulo)
            arvore.column(coluna, width=largura)
        barra = ttk.Scrollbar(quadro, orient='vertical', command=arvore.yview)
        arvore.configure(yscrollcommand=barra.set)
        barra.pack(side='right', fill='y')
        arvore.pack(side='left', fill='both', expand=True)
        return arvore

    ttk.Label(container, text='Solicitações pendentes salvas neste computador').pack(anchor='w', pady=(10, 4))
    lista = tabela(container, [('sku', 'SKU', 120), ('qtd', 'Quantidade', 110),
                               ('obs', 'Observação', 540), ('data', 'Data', 120)])
    ttk.Label(container, text='Prévia consolidada (compras já conferidas + solicitações manuais)').pack(
        anchor='w', pady=(10, 4))
    previa = tabela(container, [('sku', 'SKU', 110), ('recebido', 'Compras', 135),
                                ('manual', 'Manual', 100), ('total', 'Total a transferir', 135)])
    estado = tk.StringVar(root)
    ttk.Label(container, textvariable=estado, wraplength=850).pack(anchor='w', pady=(8, 2))
    registros = {}
    consolidados = {}
    editando = None

    def limpar():
        nonlocal editando
        editando = None
        for campo in campos:
            campo.set('')
        lista.selection_remove(*lista.selection())
        salvar.configure(text='Adicionar')
        remover.configure(state='disabled')

    def atualizar():
        try:
            pedidos = banco.list()
            limpar()
            registros.clear()
            registros.update((str(p.id), p) for p in pedidos)
            lista.delete(*lista.get_children())
            for p in pedidos:
                lista.insert('', 'end', iid=str(p.id), values=(
                    p.sku, formatar(p.quantidade), p.observacao, p.data))
            previa.delete(*previa.get_children())
            consolidados.clear()
            confirmadas = list(compras() if callable(compras) else compras)
            for linha in consolidar(confirmadas, pedidos):
                consolidados[linha.sku] = linha
                previa.insert('', 'end', iid=linha.sku, values=(
                    linha.sku, formatar(linha.recebido), formatar(linha.manual), formatar(linha.total)))
            estado.set(f'{len(pedidos)} solicitação(ões) pendente(s). '
                       + ('Prévia contém compras confirmadas.' if confirmadas else
                          'Nenhuma compra confirmada disponível nesta consulta. Prévia apenas manual.')
                       + ' Clique duas vezes em um SKU para consultar a origem.'
                       + (f' {aviso()}' if aviso and aviso() else ''))
        except (sqlite3.Error, OSError, ValueError) as erro:
            previa.delete(*previa.get_children())
            consolidados.clear()
            estado.set(f'Prévia indisponível: {erro}')

    def selecionar(_=None):
        nonlocal editando
        selecionados = lista.selection()
        if not selecionados:
            return
        p = registros[selecionados[0]]
        editando = p.id
        for campo, valor in zip(campos, (p.sku, formatar(p.quantidade), p.observacao)):
            campo.set(valor)
        salvar.configure(text='Salvar edição')
        remover.configure(state='normal')

    def gravar():
        try:
            valores = [campo.get() for campo in campos]
            if editando is None:
                banco.add(*valores)
            else:
                banco.update(editando, *valores)
            limpar()
            atualizar()
        except (sqlite3.Error, OSError, ValueError) as erro:
            messagebox.showerror('Solicitações', str(erro), parent=root)

    def excluir():
        if editando is None:
            return
        p = registros.get(str(editando))
        if not p or not messagebox.askyesno('Excluir solicitação',
                                          f'Excluir SKU {p.sku}, quantidade {formatar(p.quantidade)}?',
                                          parent=root):
            return
        try:
            banco.delete(editando)
            limpar()
            atualizar()
        except (sqlite3.Error, OSError, ValueError) as erro:
            messagebox.showerror('Solicitações', str(erro), parent=root)

    def detalhes(_=None):
        selecionados = previa.selection()
        if not selecionados:
            return
        linha = consolidados[selecionados[0]]
        compras_texto = '\n'.join(linha.referencias) or 'Nenhuma'
        pedidos_texto = '\n'.join(
            f'{formatar(p.quantidade)} — {p.data} — {p.observacao or "Sem observação"}'
            for id in linha.solicitacoes if (p := registros.get(str(id)))
        ) or 'Nenhuma'
        messagebox.showinfo(f'SKU {linha.sku}',
                            f'Compras conferidas:\n{compras_texto}\n\nSolicitações manuais:\n{pedidos_texto}',
                            parent=root)

    def copiar_lista():
        atualizar()
        if not consolidados:
            return
        texto = '\n'.join(f'{linha.sku}\t{formatar(linha.total)}' for linha in consolidados.values())
        root.clipboard_clear()
        root.clipboard_append(texto)
        estado.set(f'{len(consolidados)} SKU(s) copiado(s), com as quantidades consolidadas.'
                   + (f' {aviso()}' if aviso and aviso() else ''))

    botoes = ttk.Frame(formulario)
    botoes.grid(row=2, column=0, columnspan=3, sticky='w', pady=4)
    salvar = ttk.Button(botoes, text='Adicionar', command=gravar)
    salvar.pack(side='left', padx=4)
    ttk.Button(botoes, text='Nova solicitação', command=limpar).pack(side='left', padx=4)
    remover = ttk.Button(botoes, text='Excluir selecionada', command=excluir, state='disabled')
    remover.pack(side='left', padx=4)
    ttk.Button(botoes, text='Atualizar prévia', command=atualizar).pack(side='left', padx=4)
    ttk.Button(botoes, text='Copiar SKU e quantidade', command=copiar_lista).pack(side='left', padx=4)
    lista.bind('<<TreeviewSelect>>', selecionar)
    previa.bind('<Double-1>', detalhes)
    atualizar()
    if parent is None:
        root.mainloop()
    return root


if __name__ == '__main__':
    abrir()
