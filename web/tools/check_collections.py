"""Offline integration audit. Decode what the browser receives and reconcile it to the records
chosen by build_atlas_view.py (GlobalWrecks Core, completed, and the added Unified sources)."""
from base64 import b64decode
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import zlib

import sys

import numpy as np
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent))
from viewkit import VIEW  # noqa: E402

DATA = Path(__file__).resolve().parents[1] / 'data'
ROOT = DATA.parents[1] / 'data/processed'


def read(key):
    js = (DATA/'plates'/(key+'.js')).read_text()
    head, payload = js.rstrip().split(',"', 1)
    assert head == f'WA_PLATE("{key}"'
    return json.loads(zlib.decompress(b64decode(payload.removesuffix('");'), validate=True)))


def table(name, cols):
    path = VIEW/(name[5:]+'.parquet') if name.startswith('view/') else ROOT/(name+'.parquet')
    return pq.read_table(path,columns=cols.split()).to_pylist()


def own_words(r):
    """The words of a record a reader may search in the main files: share-alike texts stay apart."""
    texts = [] if r['text_sa'] else [r['narrative'] or '']
    for a in json.loads(r['accounts'] or '[]'):
        if not a.get('sa'):
            texts.append(' '.join(a['text'].split()))
    return ' '.join(t for t in texts if t)


def check_chart_positions(chart):
    """Every drawn point must come from one of the two published-catalogue views.

    Core wins where both views contain the same group. Compare integers at the
    exact rounding used by build_world_data, without ever logging positions.
    """
    def sites(view):
        return {r['wreck_id']: (r['lat'], r['lon']) for r in table(
            view + '/globalwrecks', 'wreck_id record_kind has_exact_coords lat lon'
        ) if r['record_kind'] == 'wreck_site' and r['has_exact_coords']}

    eligible = sites('unified') | sites('core')
    selected = sites('view')
    n = chart['n']
    assert len(selected) == n and len(chart['ids']) == n * 20
    xy = np.array([np.frombuffer(b64decode(chart[k], validate=True), dtype='<i4')
                   for k in ('lat', 'lon')]).T
    assert xy.shape == (n, 2)
    for i, pair in enumerate(xy):
        wid = 'gw_' + chart['ids'][i * 20:(i + 1) * 20]
        pos = selected.pop(wid)
        assert eligible[wid] == pos
        assert all(round(round(v, 3) * 1000) == value for v, value in zip(pos, pair))
    assert not selected
    print('Rounded positions matched to catalogue sites:', n)


def check():
    obj = read('index')
    src = (DATA/'wrecks.js').read_text()
    chart = json.loads(src[src.index('{'):src.rindex('}')+1])
    check_chart_positions(chart)
    ids = chart['ids']
    assert sha256(ids.encode()).hexdigest() == obj['fingerprint']
    core = {w['wreck_id']: w for w in table('view/globalwrecks',
        'wreck_id record_kind has_exact_coords h3_5 narrative owner engine_hp discovery_year depth_m tier has_complete_route '
        'text_sa accounts')}
    rows = obj['rows']
    words = read('words')
    assert len(core) == len(words) == len(rows)
    verified = Counter((r['wreck_id'],r['url']) for r in table('core/media','wreck_id url verified') if r['verified'])
    surfaces = table('view/gallery','wreck_id mesh_sha256 profile_sha256 png_sha256 primary rid coverage')
    shared = 0
    sites, flags, beds = {}, Counter(), set()
    for i,row in enumerate(rows):
        if i%obj['batch']==0:
            pages = read(f"page{i//obj['batch']}")
        x = pages[i%obj['batch']]
        wid = x['wreck_id']
        mapped = i < obj['n']
        assert wid == ('gw_'+ids[i*20:i*20+20] if mapped else row[12])
        r = core.pop(wid)
        assert mapped == (r['record_kind']=='wreck_site' and r['has_exact_coords'])
        assert not {'lat','lon','geometry'} & x.keys()
        assert own_words(r) == words[i]
        if r['text_sa'] and not mapped:
            assert 'narrative' not in x and x.get('sa') == 1
        assert not any(a.get('credit', {}).get('license', '').upper().startswith('CC-BY-SA') or 'BY-SA' in (a.get('credit', {}).get('license') or '')
                       for a in x.get('accounts') or [])
        shared += bool(x.get('sa'))
        for key in ('depth_m','owner','engine_hp','discovery_year'):
            assert r[key] == x.get(key)
        if mapped:
            sites[i] = r['h3_5']
        facet = {k for j,k in enumerate(obj['keys']) if row[0] & (1<<j)}
        assert ('museum' in facet)==(r['tier']==1)
        assert ('passage' in facet)==r['has_complete_route']
        assert ('bed' in facet)==bool(x.get('beds'))
        if mapped:
            flags.update(facet)
        for item in x.get('media',[]):
            verified[wid,item['url']]-=1
        for j,n in enumerate(x.get('beds',[])):
            s = surfaces[n]
            assert n not in beds and wid==s['wreck_id'] and s['primary']==(j==0)
            beds.add(n)
            if not j:
                assert sha256((DATA/'plates/relief'/(wid+'.png')).read_bytes()).hexdigest()==s['png_sha256']
    assert not core and not any(verified.values()) and len(surfaces)==len(beds)
    print('Archive, media, gallery, mapped coverage',len(rows),sum(1 for _ in verified),len(beds),flags,
          'records with share-alike pages',shared)
    # crowded places: H3 cells of resolution 5 with ten or more distinct charted positions; each
    # place holds every charted wreck of one cell
    places = read('places')
    assert len(places['rows'])==places['stats']['places']
    members = Counter(row[13] for row in rows if row[13] is not None)
    cell_of = {}
    for i,row in enumerate(rows):
        if row[13] is not None:
            assert i < obj['n'] and cell_of.setdefault(row[13], sites[i]) == sites[i]
    assert len(set(cell_of.values())) == len(cell_of) == len(places['rows'])
    in_cell = Counter(sites.values())
    for j,pl in enumerate(places['rows']):
        assert members[j]==pl[2]==in_cell[cell_of[j]] and pl[3]>=10
    crowd = places['rows']
    assert places['stats']['inPlaces']==sum(members.values()) and places['stats']['records']==len(rows)
    assert places['stats']['mapped']==obj['n'] and places['stats']['surveyed']==len({s['wreck_id'] for s in surfaces})
    # the port gazetteer that tells ports of one name apart
    gaz = obj['ports']
    named = {r['port_id'] for r in table('core/ports','port_id')}
    used = {row[k] for row in rows for k in (5,6) if row[k]}
    assert set(gaz) == used & named and all(-90<=v[1]<=90 and -180<=v[2]<=180 for v in gaz.values())
    print('Places',len(crowd),'holding',sum(members.values()),'charted wrecks; ports',len(gaz))
    # beneath the water: tile packs, the model raster and its cells
    sea = DATA/'sea'
    src = (sea/'index.js').read_text()
    index = json.loads(src[src.index('{'):src.rindex('}')+1])
    files = {p.name for p in sea.glob('p*.js')}
    assert files == {f'p{k}.js' for k in index['packs']}
    src = (sea/'cells.js').read_text()
    cells = json.loads(src[src.index('{'):src.rindex('}')+1])
    k = {name:j for j,name in enumerate(cells['keys'])}
    for r in cells['rows']:
        assert r[k['q05']] <= r[k['unfound']] <= r[k['q95']] and r[k['area']] > 0 and 0 <= r[k['direct']] <= 1
    src = (sea/'model.js').read_text()
    model = json.loads(src[src.index('{'):src.rindex('}')+1])
    assert model['n']==2048 and model['lo']<model['hi']
    print('Sea floor',len(index['packs']),'packs; model cells',len(cells['rows']))
    pressure = read('abyss')['pressure']
    assert len(pressure)==6896 and pressure[0]==1 and np.all(np.diff(pressure)>0)
    print('Pressure table OK')
    sparse = []
    for i,s in enumerate(surfaces):
        if i%obj['meshBatch']==0:
            pack = read(f"bed{i//obj['meshBatch']}")
        plate = pack[i%obj['meshBatch']]
        raw = b64decode(plate['samples'],validate=True)
        assert s['rid']==plate['rid'] and s['coverage']==plate['coverage'] and sha256(raw).hexdigest()==s['mesh_sha256']
        m = plate['mesh']
        ok = np.frombuffer(raw,dtype='<i2').reshape(m['rows'],m['cols'])!=m['nodata']
        if (ok[:-1,:-1].astype(int)+ok[1:,1:]+ok[1:,:-1]+ok[:-1,1:]).max()<3:
            sparse.append(i)
        for axis in ['north_south','west_east']:
            assert plate[axis]['step_m']>0 and len(plate[axis]['elevation_m'])>=2
    print('All meshes OK. No triangle possible in',len(sparse),'windows.')
    share_alike_apart()


def share_alike_apart():
    """No text of a share-alike source (CC BY-SA 4.0) may sit in a main data file: they live in
    the sa*.js, sapage*.js and words-sa.js files that carry the licence."""
    from viewkit import SHARE_ALIKE
    obs = pq.read_table(VIEW/'observations.parquet', columns=['source', 'narrative', 'concise_summary_en']).to_pylist()
    own = set()
    for o in obs:
        if o['source'] not in SHARE_ALIKE:
            own.update(' '.join((o[k] or '').split()) for k in ('narrative', 'concise_summary_en'))
    snippets = set()
    for o in obs:
        for k in ('narrative', 'concise_summary_en'):
            t = ' '.join((o[k] or '').split()) if o['source'] in SHARE_ALIKE else ''
            if len(t) >= 120:
                snippets.add(t[len(t)//2 - 30:len(t)//2 + 30])
    main = [(DATA/'wrecks.js').read_text(), (DATA/'meta.js').read_text()]
    main += [p.read_text() for p in sorted((DATA/'details').glob('d*.js'))]
    for p in sorted((DATA/'plates').glob('*.js')):
        if not p.name.startswith(('sa', 'words-sa', 'bed')):
            try:
                main.append(json.dumps(read(p.stem), ensure_ascii=False))
            except (ValueError, AssertionError):
                main.append(p.read_text())
    text = '\n'.join(main)
    found = [x for x in snippets if json.dumps(x, ensure_ascii=False)[1:-1] in text]
    # a passage that an open source also prints is not the share-alike source's alone
    found = [x for x in found if not any(x in t for t in own)]
    assert not found, found[:3]
    print('Share-alike texts kept apart:', len(snippets), 'passages absent from the main files')


if __name__ == '__main__':
    check()
