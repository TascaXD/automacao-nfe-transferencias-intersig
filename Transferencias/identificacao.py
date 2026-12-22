"""Conferência assistida de SC para Matriz no Vendas remoto."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from queue import Empty, SimpleQueue
from threading import Event
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog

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
    compras_automaticas = {}
    candidatos = []
    vendedores_confirmados = ()
    aviso_busca = 'Identificação automática ainda não executada.'
    em_consulta = False
    interrupcao = Event()
    mensagens = SimpleQueue()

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

    def consulta(funcao, concluir, falha=None):
        nonlocal em_consulta
        if em_consulta:
            return
        em_consulta = True
        interrupcao.clear()
        while not mensagens.empty():
            mensagens.get_nowait()
        limpar_amostra()
        estado.set('Consultando Vendas remoto…')
        for botao in botoes:
            botao.configure(state='disabled')
        parar.configure(state='normal')
        futuro = pool.submit(funcao)

        def verificar():
            nonlocal em_consulta
            try:
                while True:
                    estado.set(mensagens.get_nowait())
            except Empty:
                pass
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
                    if falha:
                        falha(estado.get())
                    return
                concluir(futuro.result())
            except Exception as erro:
                limpar_amostra()
                estado.set(f'Consulta incompleta: {erro}')
                if falha:
                    falha(estado.get())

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

    def buscar_automaticamente():
        nonlocal remoto, periodo, total, aviso_busca
        from busca_automatica import buscar as executar_busca
        if compras and not messagebox.askyesno('Nova consulta',
                'A nova busca substitui as compras conferidas nesta sessão. Continuar?', parent=root):
            return
        total = None
        periodo = (inicio.get(), fim.get())
        compras.clear()
        compras_automaticas.clear()
        candidatos.clear()
        aviso_busca = 'Consulta automática em andamento; prévia ainda incompleta.'
        atualizar_itens()

        def trabalho():
            nonlocal remoto
            remoto = Remoto()
            return executar_busca(remoto, *periodo, progresso=mensagens.put,
                                  interrompido=interrupcao.is_set, vendedores_confirmados=vendedores_confirmados)

        def pronto(resultado):
            nonlocal aviso_busca
            if periodo != (inicio.get(), fim.get()):
                estado.set('Período alterado durante a consulta. Consulte novamente.')
                aviso_busca = estado.get()
                return
            conflitos = []
            candidatos.extend(resultado.candidatos)
            for item in resultado.compras:
                if item.referencia in compras:
                    if item != compras[item.referencia]:
                        conflitos.append(item.referencia)
                    continue
                compras_automaticas[item.referencia] = item
            atualizar_itens()
            texto.configure(state='normal')
            texto.insert('1.0', resultado.relatorio)
            if conflitos:
                texto.insert('end', '\n\nConflitos com compra conferida manualmente: ' + ', '.join(conflitos))
            texto.configure(state='disabled')
            estado.set(resultado.resumo + (' | Confira conflitos com compras manuais.' if conflitos else ''))
            aviso_busca = estado.get()

        def falhou(mensagem):
            nonlocal aviso_busca
            aviso_busca = mensagem + ' Prévia incompleta.'

        consulta(trabalho, pronto, falhou)

    buscar = ttk.Button(faixa, text='Consultar grade', command=filtrar)
    buscar.pack(side='left', padx=8)
    auto = ttk.Button(faixa, text='Buscar transferências', command=buscar_automaticamente)
    auto.pack(side='left', padx=4)

    def configurar_vendedores():
        nonlocal vendedores_confirmados
        valor = simpledialog.askstring('Vendedores confirmados',
            'Informe nomes completos de F7 já conferidos como Lucas SC ou Susana, separados por ponto e vírgula. Deixe em branco para usar os nomes padrão.',
            initialvalue='; '.join(vendedores_confirmados), parent=root)
        if valor is not None:
            vendedores_confirmados = tuple(v.strip() for v in valor.split(';') if v.strip())

    vendedores = ttk.Button(faixa,text='Vendedores',command=configurar_vendedores)
    vendedores.pack(side='left', padx=4)
    parar = ttk.Button(faixa, text='Interromper', command=interromper, state='disabled')
    parar.pack(side='left')
    ler = ttk.Button(controles, text='Ler aba aberta', command=ler_aba)
    ler.pack(side='left', padx=6)
    grade = ttk.Button(controles, text='Ler página visível', command=ler_grade)
    grade.pack(side='left', padx=6)
    botoes = (buscar, auto, vendedores, ler, grade)

    itens = ttk.LabelFrame(root, text='Compras confirmadas nesta sessão', padding=8)
    itens.pack(fill='x', padx=10, pady=8)
    entrada = ttk.Frame(itens)
    entrada.pack(fill='x')
    campos = {}
    for rotulo, largura in [('Referência NF/item', 21), ('SKU', 12), ('Recebido', 10)]:
        ttk.Label(entrada, text=rotulo).pack(side='left', padx=(5, 2))
        var = tk.StringVar()
        ttk.Entry(entrada, textvariable=var, width=largura).pack(side='left')
        campos[rotulo] = var

    lista = ttk.Treeview(itens, columns=('ref', 'sku', 'recebido'), show='headings', height=3)
    for coluna, titulo in zip(lista['columns'], campos):
        lista.heading(coluna, text=titulo)
        lista.column(coluna, width=150)
    lista.pack(fill='x', pady=4)

    def atualizar_itens():
        lista.delete(*lista.get_children())
        for item in compras_confirmadas():
            lista.insert('', 'end', values=(item.referencia, item.sku, formatar(item.recebido)))

    def compras_confirmadas():
        return tuple(compras.values()) + tuple(compras_automaticas.values())

    def retirar():
        selecionados = lista.selection()
        if selecionados and messagebox.askyesno('Retirar', 'Retirar os itens selecionados da conferência desta sessão?', parent=root):
            for linha in selecionados:
                ref = str(lista.set(linha, 'ref'))
                compras.pop(ref, None)
                compras_automaticas.pop(ref, None)
            atualizar_itens()

    def adicionar():
        referencia, sku, recebido = (v.get().strip() for v in campos.values())
        try:
            if not referencia or not sku:
                raise ValueError('Informe a nota, o item e o SKU interno.')
            if not messagebox.askyesno('Compra conferida', 'Você conferiu que esta compra é posterior à última transferência e confirmou destino Matriz, SKU e quantidade?', parent=root):
                return
            item = CompraConfirmada(validar_sku(sku), quantidade(recebido), referencia)
            consolidar([item], [])
            if (referencia in compras or referencia in compras_automaticas) and not messagebox.askyesno('Atualizar item', 'A referência já existe. Substituir a quantidade anterior?', parent=root):
                return
            compras_automaticas.pop(referencia, None)
            compras[referencia] = item
            atualizar_itens()
            estado.set(f'{len(compras)} item(ns) conferido(s) manualmente. Abra a lista consolidada para revisar.')
        except (ValueError, TypeError) as erro:
            messagebox.showerror('Confira os dados', str(erro), parent=root)

    ttk.Button(entrada, text='Incluir', command=adicionar).pack(side='left', padx=5)
    botoes_itens = ttk.Frame(itens)
    botoes_itens.pack(fill='x')
    ttk.Button(botoes_itens, text='Retirar selecionados', command=retirar).pack(side='right', padx=4)

    def revisar_candidatos():
        if not candidatos:
            messagebox.showinfo('Revisão', 'Nenhum item identificado disponível nesta consulta.', parent=root)
            return
        janela = tk.Toplevel(root)
        janela.title('Itens identificados para revisão')
        janela.geometry('830x410')
        arvore = ttk.Treeview(janela, columns=('ref','fat','sku','qtd'), show='headings', selectmode='browse')
        for coluna,titulo in zip(arvore['columns'], ('Referência','Faturamento','SKU','Recebido')):
            arvore.heading(coluna, text=titulo)
            arvore.column(coluna, width=155)
        arvore.pack(fill='both', expand=True, padx=10, pady=10)
        copia = tuple(candidatos)
        for idx,item in enumerate(copia):
            arvore.insert('', 'end', iid=str(idx), values=(item.referencia,item.faturamento,item.sku,
                formatar(item.recebido) if item.recebido is not None else 'Revisar'))
        motivo = tk.StringVar(value='Selecione um item e confira a entrada e as transferências anteriores no Vendas.')
        ttk.Label(janela,textvariable=motivo,wraplength=790).pack(padx=10, pady=5)

        def selecionar(_=None):
            linhas = arvore.selection()
            if linhas:
                item = copia[int(linhas[0])]
                motivo.set(' | '.join(item.pendencias) or 'Confira a origem e a quantidade recebida antes de aceitar.')

        def preencher():
            linhas = arvore.selection()
            if not linhas:
                return
            item = copia[int(linhas[0])]
            if item not in candidatos:
                messagebox.showwarning('Revisão','A consulta mudou. Abra a revisão novamente.',parent=janela)
                janela.destroy()
                return
            recebido = formatar(item.recebido) if item.recebido is not None else ''
            for campo,valor in zip(campos.values(),(item.referencia,item.sku,recebido)):
                campo.set(valor)
            estado.set('Confira o destino Matriz e a quantidade recebida antes de incluir.')
            janela.destroy()

        arvore.bind('<<TreeviewSelect>>',selecionar)
        ttk.Button(janela,text='Conferir item selecionado',command=preencher).pack(pady=8)

    ttk.Button(botoes_itens,text='Revisar itens identificados',command=revisar_candidatos).pack(side='right', padx=4)
    ttk.Button(root, text='Solicitações manuais e lista consolidada',
               command=lambda: abrir_solicitacoes(root, compras=compras_confirmadas,
                   aviso=lambda: aviso_busca)).pack(pady=8)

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
