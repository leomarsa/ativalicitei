"""Ícones lineares originais AtivaLICITEI, renderizados pelo próprio Tk."""
import tkinter as tk

# Traços em uma grade 24 × 24. Sem dependência de fontes ou imagens externas.
TRACOS = {
    'dashboard': [('r',3,3,10,10),('r',14,3,21,10),('r',3,14,10,21),('r',14,14,21,21)],
    'radar': [('o',3,3,21,21),('o',7,7,17,17),('o',11,11,13,13),('l',12,12,20,4)],
    'licitacoes': [('l',5,3,15,3,20,8,20,21,5,21,5,3),('l',15,3,15,8,20,8),('l',8,12,17,12),('l',8,16,17,16)],
    'fornecedores': [('o',8,3,16,11),('l',3,21,3,18,6,15,18,15,21,18,21,21)],
    'cotacoes': [('r',4,3,20,21),('l',4,8,20,8),('l',9,8,9,21),('l',4,13,20,13),('l',4,17,20,17)],
    'despesas': [('r',3,5,21,19),('l',3,9,21,9),('l',7,15,11,15),('l',16,15,18,15)],
    'ia': [('l',12,2,14,9,21,12,14,14,12,22,10,14,3,12,10,9,12,2),('l',20,2,20,6),('l',18,4,22,4)],
    'relatorios': [('l',3,3,3,21,21,21),('l',7,17,7,12),('l',12,17,12,7),('l',17,17,17,4)],
    'automacoes': [('l',13,2,4,14,11,14,10,22,20,10,13,10,13,2)],
    'whatsapp': [('l',4,4,20,4,20,17,10,17,4,21,4,4),('l',8,9,16,9),('l',8,13,14,13)],
    'config': [('o',4,4,20,20),('o',9,9,15,15),('l',12,1,12,4),('l',12,20,12,23),('l',1,12,4,12),('l',20,12,23,12),('l',4,4,6,6),('l',18,18,20,20),('l',4,20,6,18),('l',18,6,20,4)],
    'sair': [('l',12,3,4,3,4,21,12,21),('l',9,12,22,12),('l',17,7,22,12,17,17)],
    'menu': [('l',4,6,20,6),('l',4,12,20,12),('l',4,18,20,18)],
    'valor': [('l',12,2,22,12,12,22,2,12,12,2),('l',12,6,18,12,12,18,6,12,12,6)],
    'enviadas': [('l',3,4,22,12,3,20,7,12,3,4),('l',7,12,22,12)],
    'lucro': [('l',3,20,3,4),('l',3,20,21,20),('l',6,16,12,10,16,13,22,5),('l',17,5,22,5,22,10)],
    'prazos': [('r',3,5,21,21),('l',3,10,21,10),('l',8,2,8,7),('l',16,2,16,7),('l',7,14,11,14),('l',7,17,15,17)],
    'etapas': [('l',4,5,20,5),('l',4,12,15,12),('l',4,19,10,19)],
    'alertas': [('l',5,18,19,18,17,15,17,9,15,5,9,5,7,9,7,15,5,18),('l',10,21,14,21)],
    'clima': [('l',4,16,4,12,7,9,10,9,12,5,16,5,19,9,19,11,22,13,22,17,19,19,6,19,4,16)],
    'relogio': [('o',3,3,21,21),('l',12,6,12,12,17,15)],
    'dolar': [('l',12,2,12,22),('l',18,6,8,6,6,8,6,10,8,12,16,12,18,14,18,16,16,18,6,18)],
}

def desenhar(canvas, nome, cor, tamanho=20):
    canvas.delete('icone')
    fator = tamanho/24
    for tipo,*coords in TRACOS.get(nome, TRACOS['licitacoes']):
        xy = [v*fator+2 for v in coords]
        kw = {'tags':'icone','width':max(1.3,tamanho/12)}
        if tipo=='l': canvas.create_line(*xy,fill=cor,capstyle='round',joinstyle='round',**kw)
        elif tipo=='r': canvas.create_rectangle(*xy,outline=cor,**kw)
        else: canvas.create_oval(*xy,outline=cor,**kw)

def icone(parent,nome,cor,bg,tamanho=20):
    c=tk.Canvas(parent,width=tamanho+4,height=tamanho+4,bg=bg,highlightthickness=0,bd=0)
    desenhar(c,nome,cor,tamanho)
    return c

TRACOS.update({
    "apoio": [("l",12,21,4,13,3,9,5,5,9,4,12,7,15,4,19,5,21,9,20,13,12,21)],
    "novo": [("l",12,4,12,20),("l",4,12,20,12)],
    "atualizar": [("l",20,9,20,4,15,4),("l",20,4,20,9,17,12),("l",4,15,4,20,9,20),("l",4,20,4,15,7,12),("l",6,8,9,5,14,5,18,8),("l",18,16,15,19,10,19,6,16)],
})

def imagem(parent, nome, cor, tamanho=16):
    from PIL import Image, ImageDraw, ImageTk
    fator = tamanho/24*3
    img = Image.new('RGBA',(tamanho*3,tamanho*3))
    d = ImageDraw.Draw(img)
    for tipo,*coords in TRACOS.get(nome,TRACOS['licitacoes']):
        xy = [round(v*fator) for v in coords]
        if tipo == 'l': d.line(xy,fill=cor,width=4,joint='curve')
        elif tipo == 'r': d.rectangle(xy,outline=cor,width=4)
        else: d.ellipse(xy,outline=cor,width=4)
    return ImageTk.PhotoImage(img.resize((tamanho,tamanho), Image.Resampling.LANCZOS),master=parent)

def botao(botao, nome, cor, texto=None):
    botao._icone_ui = imagem(botao,nome,cor)
    botao.configure(image=botao._icone_ui,compound='left')
    if texto is not None: botao.configure(text=texto)
    return botao
