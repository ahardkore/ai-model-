"""Extract a small offline GeoNames table; geonamescache only needed to rebuild."""
import json
from pathlib import Path

if __name__=='__main__':
    from geonamescache import GeonamesCache
    countries=GeonamesCache().get_countries()
    data={code:[row['name'],row['capital']] for code,row in countries.items() if row['capital']}
    Path('countries.json').write_text(json.dumps(data,ensure_ascii=False,sort_keys=True,indent=1)+'\n',encoding='utf8')
