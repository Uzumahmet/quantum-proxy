"""Generate the offline map from Natural Earth ne_50m_admin_0_countries.geojson.
Rebuild with Python 3.12 and Shapely 2.1 (not required at runtime).
"""
from math import radians, cos, sin, sqrt
import json
from pathlib import Path
from shapely.geometry import shape, box

ROOT = Path(__file__).resolve().parents[1]
regions = {
    "NO": ("Norveç",10.75,59.91), "NL": ("Hollanda",4.90,52.37),
    "PL": ("Polonya",21.01,52.23), "CH": ("İsviçre",8.54,47.37),
    "RO": ("Romanya",26.10,44.43), "TR": ("Türkiye",32.86,39.93),
}
def project(lon,lat):
    # Lambert azimuthal equal-area, centered on Europe.
    x,y,o = radians(lon-17),radians(lat),radians(50)
    k = 1410*sqrt(2/(1+sin(o)*sin(y)+cos(o)*cos(y)*cos(x)))
    return round(730+k*cos(y)*sin(x),1),round(500-k*(cos(o)*sin(y)-sin(o)*cos(y)*cos(x)),1)

def path(points):
    return "M"+" ".join("%g,%g"%project(*p) for p in points)

def build():
    raw=json.loads((ROOT/"build/ne50.json").read_text("utf8"))
    area=box(-68,9,99,84)
    grid=[path((j,i) for j in range(-65,99,2)) for i in range(10,85,5)]
    grid.extend(path((i,j) for j in range(10,85,2)) for i in range(-65,99,10))
    out=['<svg xmlns="http://www.w3.org/2000/svg">','<path class="geo-grid" d="'+''.join(grid)+'"/>','<g class="map-countries">']
    for feat in raw['features']:
        geo=shape(feat['geometry'])
        if not geo.intersects(area):
            continue
        code=feat['properties']['ISO_A2_EH']
        data=[]
        geo=geo.intersection(area).simplify(.048)
        for poly in getattr(geo,'geoms',[geo]):
            if poly.area<.009 or poly.geom_type!="Polygon":
                continue
            data.append(path(list(poly.exterior.coords)[:-1])+"Z")
            for hole in poly.interiors:
                data.append(path(list(hole.coords)[:-1])+"Z")
        if data:
            key=' id="map-poly-'+regions[code][0]+'" class="geo-region"' if code in regions else ""
            out.append('<path'+key+' fill-rule="evenodd" d="'+''.join(data)+'"/>')
    out.extend(['</g>','</svg>'])
    (ROOT/"web/assets/europe.svg").write_text("\n".join(out),"utf8")
    for name,x,y in regions.values():
        print(name,project(x,y))

if __name__=="__main__":
    build()
