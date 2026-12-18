"""Executar com uv run --python 3.13 --with shapely --with pyproj --with pyshp preparar_malha.py PI2024.zip"""
import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZipFile

import shapefile
import shapely as geo
from pyproj import CRS, Transformer

fonte = "https://geoftp.ibge.gov.br/organizacao_do_territorio/malhas_territoriais/malhas_municipais/municipio_2024/UFs/PI/PI_Municipios_2024.zip"
arquivo = Path(sys.argv[1])
with ZipFile(arquivo) as pacote:
    crs = CRS.from_wkt(pacote.read(next(n for n in pacote.namelist() if n.endswith('.prj'))).decode())
assert crs.to_epsg() == 4674
converter = Transformer.from_crs(crs, 4326, always_xy=True)
with shapefile.Reader(str(arquivo)) as shp:
    registros = list(shp.iterShapeRecords())
nomes = [(r.record.CD_MUN, r.record.NM_MUN) for r in registros]
assert len(nomes) == len(set(c for c, n in nomes)) == 224
assert all(len(c) == 7 and c.startswith('22') and c.isdigit() and n for c, n in nomes)
formas = [geo.geometry.shape(r.shape.__geo_interface__) for r in registros]
formas = geo.transform(formas, converter.transform, interleaved=False)
print(geo.coverage_is_valid(formas),sum(~geo.is_valid(formas)))
formas = geo.set_precision(formas, 0.0000001)
assert geo.coverage_is_valid(formas)
simples = geo.coverage_simplify(formas, 0.0008)
assert geo.coverage_is_valid(simples) and all(geo.is_valid(simples))
assert all(g.geom_type in ('Polygon','MultiPolygon') and not g.is_empty for g in simples)
print('Maior variação relativa de área em coordenadas geográficas', max(abs(geo.area(simples)/geo.area(formas)-1)))
dados = dict(type='FeatureCollection', fonte=fonte, ano=2024,
             sha256_zip=hashlib.sha256(arquivo.read_bytes()).hexdigest(),
             processo='IBGE SIRGAS 2000 EPSG:4674 para WGS84 EPSG:4326 (longitude, latitude) via PROJ. Grade 0,0000001 grau e simplificação conjunta Shapely coverage_simplify 0,0008 grau. Uso temático.',
             features=[dict(type='Feature', properties=dict(codigo=c, nome=n),
                            geometry=json.loads(geo.to_geojson(g))) for (c,n),g in zip(nomes,simples)])
Path('static/geojson/piaui_municipios.geojson').write_text(
    json.dumps(dados, ensure_ascii=False, separators=(',', ':')), encoding='utf8')
