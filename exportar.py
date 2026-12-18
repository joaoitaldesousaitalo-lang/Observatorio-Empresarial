"""Renderizadores em memória. Nenhum caminho ou recurso externo vem do cliente."""
import csv
from io import BytesIO, StringIO
from math import ceil
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.formatting.rule import DataBarRule
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, LongTable, TableStyle, Spacer, Flowable, CondPageBreak

MARINHO,AZUL,DESTAQUE,GELO,BRANCO="102D55","164B8D","2563EB","F1F5F9","FFFFFF"
MARCA="JUCEPI   /   Observatório Empresarial do Piauí"
AVISO="Dados demonstrativos"


def formatar(x,pct=False):
    if x is None:
        return "—"
    if not isinstance(x,(int,float)):
        return str(x)
    bruto=f"{x:,.2f}" if pct or isinstance(x,float) else f"{x:,}"
    return bruto.translate(str.maketrans(",.",".,"))+("%" if pct else "")


def seguro(x):
    if isinstance(x,str) and x.lstrip(" \t\r\n\ufeff").startswith(("=","+","-","@")):
        return "'"+x
    return x


def csv_relatorio(d):
    arquivo=StringIO(newline="")
    writer=csv.writer(arquivo,delimiter=";",quoting=csv.QUOTE_MINIMAL)
    writer.writerow(["Instituição","Natureza","Relatório","Período","Filtros","Geração (UTC-3)",
                     "Seção","Linha","Campo","Valor","Unidade"])
    meta=[MARCA,AVISO,d["titulo"],d["periodo"],d["filtros"],d["gerado"]]
    # Formato longo mantém o mesmo número de colunas para todas as seções.
    for s in [{"nome":"Resumo Executivo","colunas":["Resumo"],"linhas":[[d["resumo"]]],"pct":[]},*d["secoes"]]:
        for n,row in enumerate(s["linhas"],1):
            for j,x in enumerate(row):
                v=str(x).replace(".",",") if isinstance(x,float) else seguro(x)
                writer.writerow([*meta,s["nome"],n,s["colunas"][j],v,"%" if j in s["pct"] else ""])
    return arquivo.getvalue().encode("utf-8-sig")


def excel(d):
    wb=Workbook()
    wb.remove(wb.active)
    wb.properties.creator="JUCEPI"
    wb.properties.title=d["titulo"]
    resumo=dict(nome="Resumo Executivo",colunas=["Referência","Descrição"],pct=[],linhas=[
        ["Relatório",d["titulo"]],["Período",d["periodo"]],["Filtros",d["filtros"]],
        ["Resumo",d["resumo"]],["Geração",d["gerado"]+" (UTC-3)"],["Fonte",MARCA+" · "+AVISO]])
    def fundo(c):
        return PatternFill("solid",fgColor=c)
    borda=Border(bottom=Side(style="thin",color="DCE5F1"))
    for s in [resumo,*d["secoes"]]:
        ws=wb.create_sheet(s["nome"])
        ws.sheet_view.showGridLines=False
        ws.sheet_properties.pageSetUpPr.fitToPage=True
        ws.sheet_properties.tabColor=DESTAQUE if ws.title=="Indicadores" else AZUL
        ws.page_setup.orientation="landscape"
        ws.page_setup.paperSize=ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth=1
        ws.page_setup.fitToHeight=0
        ws.print_title_rows="1:4"
        ws.freeze_panes="B5"
        n=len(s["colunas"])
        for i,t in enumerate([MARCA+"    |    "+AVISO,s["nome"]+"    •    "+d["periodo"],d["titulo"]+"    /    "+d["gerado"]+" UTC-3"],1):
            ws.merge_cells(start_row=i,start_column=1,end_row=i,end_column=n)
            cell=ws.cell(i,1,t)
            cell.fill=fundo([MARINHO,AZUL,GELO][i-1])
            cell.font=Font(name="Calibri",size=13 if i==2 else 11,bold=i!=3,color=MARINHO if i==3 else BRANCO)
            cell.alignment=Alignment(vertical="center",indent=1,wrap_text=True)
            ws.row_dimensions[i].height=32 if i!=3 else 36
        for j,t in enumerate(s["colunas"],1):
            letra=get_column_letter(j)
            largura=max(16,len(t)+5,max((len(str(r[j-1]))+3 for r in s["linhas"] if isinstance(r[j-1],str)),default=0))
            ws.column_dimensions[letra].width=([23,93][j-1] if n==2 else min(44,largura))
            c=ws.cell(4,j,t)
            c.fill=fundo(DESTAQUE)
            c.font=Font(color=BRANCO,bold=True)
            c.alignment=Alignment(vertical="center",horizontal="center",wrap_text=True)
        ws.row_dimensions[4].height=32
        for i,row in enumerate(s["linhas"],5):
            altura=27
            for j,x in enumerate(row,1):
                pct=j-1 in s["pct"]
                numero=isinstance(x,(float,int))
                c=ws.cell(i,j,x/100 if pct and numero else x)
                if isinstance(x,str):
                    c.data_type="s"
                    largura=ws.column_dimensions[get_column_letter(j)].width
                    altura=max(altura,18*ceil(len(x)/(largura*.82))+9)
                c.number_format='0.00%' if pct else '#,##0.00' if isinstance(x,float) else '#,##0' if numero else 'General'
                c.font=Font(name="Calibri",size=12 if ws.title=="Indicadores" else 11,
                            color=MARINHO,bold=ws.title=="Indicadores" or j==1)
                c.alignment=Alignment(horizontal="right" if numero else "left",vertical="center",wrap_text=True)
                c.fill=fundo("DBEAFE" if ws.title=="Indicadores" else GELO if i%2 else BRANCO)
                c.border=borda
            ws.row_dimensions[i].height=min(405,altura)
        ws.auto_filter.ref=f"A4:{get_column_letter(n)}{ws.max_row}"
        for j,t in enumerate(s["colunas"],1):
            if t in ("Aberturas","Ativas","Saldo") and ws.max_row>5:
                letra=get_column_letter(j)
                ws.conditional_formatting.add(f"{letra}5:{letra}{ws.max_row}",
                    DataBarRule(start_type="min",end_type="max",color="93C5FD"))
    out=BytesIO()
    wb.save(out)
    return out.getvalue()


def cor(hexadecimal):
    return HexColor("#"+hexadecimal)


class Barras(Flowable):
    def __init__(self,pares,largura,taxa):
        super().__init__()
        self.pares=pares
        self.width=largura
        self.height=18*len(pares)+14
        self.taxa=taxa

    def draw(self):
        c=self.canv
        valores=[x for _,x in self.pares if x is not None]
        minimo,maximo=min([0,*valores]),max([0,*valores])
        escala=(self.width-265)/(maximo-minimo or 1)
        zero=168-minimo*escala
        c.setStrokeColor(cor("9DB2CE"))
        c.line(zero,4,zero,self.height-4)
        for i,(nome,x) in enumerate(self.pares):
            y=self.height-17-i*18
            c.setFillColor(cor(MARINHO))
            fonte=9
            while c.stringWidth(nome,"Helvetica",fonte)>161 and fonte>5:
                fonte-=0.5
            c.setFont("Helvetica",fonte)
            c.drawString(0,y,nome)
            c.setFont("Helvetica-Bold",8)
            c.drawRightString(self.width,y,formatar(x,self.taxa))
            if x is not None:
                c.setFillColor(cor(DESTAQUE if x>=0 else AZUL))
                c.rect(zero,y-1,x*escala,9,fill=1,stroke=0)


def pdf(d):
    out=BytesIO()
    tamanho=landscape(A4) if d["orientacao"]=="paisagem" else A4
    w,h=tamanho
    doc=SimpleDocTemplate(out,pagesize=tamanho,leftMargin=34,rightMargin=34,topMargin=72,bottomMargin=54,
                          author="JUCEPI",title=d["titulo"])
    largura=doc.width-12
    def pagina(c,_):
        c.saveState()
        c.setFillColor(cor(MARINHO))
        c.rect(0,h-52,w,52,fill=1,stroke=0)
        c.setFillColor(cor(BRANCO))
        c.setFont("Helvetica-Bold",12)
        c.drawString(39,h-31,MARCA)
        c.setFont("Helvetica",9)
        c.drawRightString(w-39,h-31,AVISO)
        c.setStrokeColor(cor(DESTAQUE))
        c.line(39,41,w-39,41)
        c.setFillColor(cor(AZUL))
        c.setFont("Helvetica",8)
        c.drawString(39,26,d["periodo"]+"   /   "+d["gerado"]+" UTC-3   /   Fonte: SQLite demonstrativo da JUCEPI")
        c.drawRightString(w-39,26,f"Página {c.getPageNumber()}")
        c.restoreState()
    def p(t,tam=10,bold=False,fg=MARINHO,align=0,keep=False):
        return Paragraph(escape(str(t)),ParagraphStyle("texto",fontName="Helvetica-Bold" if bold else "Helvetica",
                         fontSize=tam,leading=tam*1.35,textColor=cor(fg),alignment=align,keepWithNext=keep))
    def titulo(t):
        return p(t,13,True,AZUL,keep=True)
    story=[p(d["titulo"],20,True),p(d["periodo"],12,True,DESTAQUE),Spacer(1,8),
           p(d["filtros"],9),Spacer(1,12),titulo("Resumo executivo"),p(d["resumo"]),Spacer(1,12)]
    for s in d["secoes"]:
        nome=s["nome"]
        n=len(s["colunas"])
        pesos=([1,4] if n==2 else [0.65,2.7,1,1.2,1,1,1.2,1,0.7] if n==9 else
               [2.4]+[1.1]*(n-1) if nome in ("Comparativos","Setores Econômicos") else [1]*n)
        dados=[[p(t,8,True,BRANCO) for t in s["colunas"]]]
        for row in s["linhas"]:
            dados.append([p(formatar(x,j in s["pct"]),8.5,nome=="Indicadores",align=0 if isinstance(x,str) else 2)
                          for j,x in enumerate(row)])
        tabela=LongTable(dados,colWidths=[largura*f/sum(pesos) for f in pesos],repeatRows=1,
                         splitByRow=1,splitInRow=1,hAlign="LEFT")
        tabela.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),cor(AZUL)),
            ("ROWBACKGROUNDS",(0,1),(-1,-1),[cor(GELO),cor(BRANCO)]),
            ("VALIGN",(0,0),(-1,-1),"MIDDLE"),("LINEBELOW",(0,0),(-1,-1),.3,cor("D7E2F1")),
            ("LEFTPADDING",(0,0),(-1,-1),4),("RIGHTPADDING",(0,0),(-1,-1),4),
            ("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5)]))
        story.extend([CondPageBreak(112),titulo(nome),Spacer(1,5),tabela,Spacer(1,13)])
        if nome=="Indicadores":
            alvo={"ranking":"Ranking Municipal","municipal":"Setores Econômicos","setor":"Setores Econômicos",
                  "mensal":"Setores Econômicos","comparativo":"Comparativos"}.get(d["tipo"],"Histórico Empresarial")
            sec=next(v for v in d["secoes"] if v["nome"]==alvo)
            indice=["ativas","aberturas","baixas","saldo","crescimento","participacao"].index(d["indicador"])
            j=5 if alvo=="Comparativos" else indice+(2 if alvo=="Ranking Municipal" else 1)
            rows=sec["linhas"]
            if alvo=="Histórico Empresarial":
                rows=rows[-12:]
            else:
                rows=rows[:12]
            pares=[(r[1 if alvo=="Ranking Municipal" else 0],r[j]) for r in rows]
            if any(x is not None for _,x in pares):
                story.extend([titulo(d["rotulo"]+" · "+alvo+f" ({len(rows)} de {len(sec['linhas'])})"),
                              Barras(pares,largura,j in sec["pct"]),Spacer(1,12)])
    doc.build(story,onFirstPage=pagina,onLaterPages=pagina)
    return out.getvalue()
