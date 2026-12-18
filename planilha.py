"""Contrato de importação local: somente tabelas de valores estáticos."""
import csv
import re
import unicodedata
from io import BytesIO, StringIO
from zipfile import ZipFile, is_zipfile

from defusedxml.ElementTree import iterparse
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill


LIMITE = 2000
TAMANHO = 2 * 1024 * 1024
COLUNAS = ["municipio", "setor", "ano", "mes", "empresas_ativas", "aberturas", "baixas"]


def normalizar(texto):
    texto = unicodedata.normalize("NFD", str(texto).strip().casefold())
    return "".join(c for c in texto if not unicodedata.combining(c))


def modelo(db):
    wb = Workbook()
    dados = wb.active
    dados.title = "Dados"
    dados.append(COLUNAS)
    dados.append(["Teresina", "Serviços", 2025, 1, 29653, 325, 192])
    dados.append(["Parnaíba", "Comércio", 2027, 1, 5800, 65, 23])
    guia = wb.create_sheet("Instruções")
    guia.append(["JUCEPI | Modelo demonstrativo"])
    for texto in (
        "Substitua os dois exemplos fictícios da aba Dados. O primeiro demonstra uma duplicata.",
        "Use somente dados fictícios. Uma linha por município, setor, ano e mês.",
        "Informe o estoque de ativas no fim do mês e as aberturas e baixas do mês.",
        "Ano com quatro dígitos, mês de 1 a 12 e contagens inteiras de 0 a 999.999.999.",
        "Sem fórmulas, macros ou células vazias. Máximo de 2.000 registros e 2 MiB.",
        "Municípios: " + ", ".join(r[0] for r in db.execute("SELECT nome FROM municipios ORDER BY nome")),
        "Setores: " + ", ".join(r[0] for r in db.execute("SELECT nome FROM setores ORDER BY nome")),
    ):
        guia.append([texto])
    for aba in wb:
        aba.freeze_panes = "A2"
        for celula in aba[1]:
            celula.font = Font(color="FFFFFF", bold=True)
            celula.fill = PatternFill("solid", fgColor="164B8D")
            aba.column_dimensions[celula.column_letter].width = 24 if aba == dados else 160
    saida = BytesIO()
    wb.save(saida)
    saida.seek(0)
    return saida


def verificar_zip(arquivo):
    # Lista restrita de partes OOXML. Não extrair arquivos para o disco.
    with ZipFile(arquivo) as z:
        itens = z.infolist()
        if (len(itens) > 60 or len(set(z.namelist())) != len(itens)
                or sum(i.file_size for i in itens) > 12 * 1024**2):
            raise ValueError("XLSX excessivamente grande ou com partes duplicadas.")
        for item in itens:
            nome = item.filename
            if item.is_dir():
                continue
            if (item.flag_bits & 1 or item.file_size > 200 * max(item.compress_size, 1)
                    or not re.fullmatch(r"\[Content_Types\]\.xml|_rels/\.rels|docProps/(app|core)\.xml|"
                                        r"xl/(_rels/workbook\.xml\.rels|workbook\.xml|styles\.xml|"
                                        r"sharedStrings\.xml|theme/theme\d+\.xml|worksheets/sheet[12]\.xml)", nome)):
                raise ValueError("XLSX com conteúdo não permitido, protegido ou excessivamente compactado.")
            with z.open(item) as parte:
                referencia = "?"
                ultima_linha = 0
                for evento, el in iterparse(parte, events=("start", "end"), forbid_dtd=True):
                    if evento == "start":
                        if el.tag.endswith("}row"):
                            numero = int(el.get("r", 0))
                            if numero <= ultima_linha or numero > LIMITE+1:
                                raise ValueError(f"Linha {numero}: ordem inválida ou limite de 2.000 registros excedido.")
                            ultima_linha = numero
                        if el.tag.endswith("}c"):
                            referencia = el.get("r", "?")
                        continue
                    tag = el.tag.split("}")[-1]
                    if (tag in {"f", "formula", "formula1", "formula2", "definedName", "oleObject",
                                "hyperlink", "externalReference", "connection"}
                            or el.get("TargetMode", "").lower() == "external"
                            or "macro" in el.get("ContentType", "").lower()):
                        raise ValueError("Fórmula ou conteúdo ativo não permitido. Célula/linha: "
                                         + str(referencia if tag == "f" else nome))
                    if tag == "row" and int(el.get("r", 0)) > LIMITE+1:
                        raise ValueError("Limite de 2.000 registros excedido.")
                    if tag == "c" and not re.fullmatch(r"[A-G][1-9]\d{0,3}", el.get("r", "")):
                        raise ValueError("Célula fora das sete colunas do modelo: " + el.get("r", "?"))
                    el.clear()


def ler_xlsx(conteudo):
    arquivo = BytesIO(conteudo)
    if not conteudo.startswith(b"PK\x03\x04") or not is_zipfile(arquivo):
        raise ValueError("O conteúdo não corresponde a uma planilha XLSX.")
    verificar_zip(arquivo)
    wb = load_workbook(arquivo, read_only=True, keep_links=False, data_only=False)
    try:
        if len(wb.sheetnames) > 1 and wb.sheetnames[1:] != ["Instruções"]:
            raise ValueError("Use uma aba de dados e, opcionalmente, a aba Instruções do modelo.")
        aba = wb.worksheets[0]
        aba.reset_dimensions()
        return [(n, list(linha)) for n, linha in enumerate(aba.values, 1)]
    finally:
        wb.close()


def ler_csv(conteudo):
    if b"\0" in conteudo or is_zipfile(BytesIO(conteudo)):
        raise ValueError("Conteúdo incompatível com CSV.")
    try:
        texto = conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = conteudo.decode("cp1252")
    if not texto.strip():
        return []
    separador = ";" if ";" in texto.splitlines()[0] else ","
    leitor = csv.reader(StringIO(texto, newline=""), delimiter=separador, strict=True)
    linhas = []
    try:
        for linha in leitor:
            if len(linhas) > LIMITE:
                raise ValueError("Limite de 2.000 registros excedido.")
            if len(linha) > 7:
                raise ValueError(f"Linha {leitor.line_num}: colunas excedentes.")
            linhas.append((leitor.line_num, linha))
    except csv.Error as exc:
        raise ValueError(f"Linha {leitor.line_num}: CSV malformado.") from exc
    return linhas


def ler(conteudo, extensao):
    if not conteudo:
        raise ValueError("Arquivo vazio.")
    if extensao not in (".csv", ".xlsx"):
        raise ValueError("Use apenas CSV ou XLSX.")
    try:
        linhas = (ler_csv if extensao == ".csv" else ler_xlsx)(conteudo)
    except (UnicodeError, KeyError, IndexError) as exc:
        raise ValueError("Arquivo malformado ou codificação incompatível.") from exc
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Não foi possível ler o arquivo com segurança.") from exc
    if len(linhas) < 2:
        raise ValueError("Arquivo vazio ou sem linhas de dados.")
    if len(linhas)-1 > LIMITE:
        raise ValueError("Limite de 2.000 registros excedido.")
    cab = [normalizar(c).replace(" ", "_") for c in linhas[0][1]]
    cab = ["empresas_ativas" if c == "ativas" else c for c in cab]
    if sorted(cab) != sorted(COLUNAS):
        raise ValueError("Linha 1: use exatamente as colunas " + ", ".join(COLUNAS))
    return [(n, [valores[cab.index(c)] if cab.index(c) < len(valores) else None for c in COLUNAS])
            for n, valores in linhas[1:]]
