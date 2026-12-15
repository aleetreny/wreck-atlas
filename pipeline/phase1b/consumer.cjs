// Offline integration test using the same binaries a static consumer loads.
const path = require('node:path')
const fs = require('node:fs')
const assert = require('node:assert/strict')
const wasm = require('@duckdb/duckdb-wasm/blocking')
const { PMTiles } = require('pmtiles')
async function check(root, mode) {
  const load = name => fs.readFileSync(path.join(root, mode, name))
  const expected = JSON.parse(load('summary.json'))
  const dir = path.dirname(require.resolve('@duckdb/duckdb-wasm/blocking'))
  const db = await wasm.createDuckDB({
    mvp: { mainModule: path.join(dir,'duckdb-mvp.wasm') },
    eh: { mainModule: path.join(dir,'duckdb-eh.wasm') }
  }, new wasm.VoidLogger(), wasm.NODE_RUNTIME)
  await db.instantiate()
  for (const name of ['globalwrecks.duckdb','globalwrecks.parquet','routes.parquet','ports.parquet']) {
    db.registerFileBuffer(name,new Uint8Array(load(name)))
  }
  const con = db.connect()
  const n = q => Number(con.query(q).get(0).n)
  const count = (table, where='true') => n('select count(*) n from '+table+' where '+where)
  assert.equal(count("'globalwrecks.parquet'"),expected.entities)
  assert.equal(count("'routes.parquet' r join 'ports.parquet' a on a.port_id=r.origin_id join 'ports.parquet' b on b.port_id=r.destination_id","a.port_id<>b.port_id"),expected.routes)
  const featured = con.query(`SELECT wreck_id, name, year_for_filter, richness_score, gallery_rid
    FROM 'globalwrecks.parquet' WHERE tier = 1 AND has_exact_coords AND mbes_supported
    ORDER BY richness_score DESC, wreck_id LIMIT 50`)
  assert.equal(featured.numRows,50)
  const trips = con.query(`SELECT r.wreck_id, r.origin_km, r.destination_km, a.port_id, b.port_id
    FROM 'routes.parquet' r
    JOIN 'ports.parquet' a ON a.port_id = r.origin_id
    JOIN 'ports.parquet' b ON b.port_id = r.destination_id
    WHERE r.record_kind = 'wreck_site' AND r.has_exact_coords`)
  assert.equal(trips.numRows,expected.exact_routes)
  con.query("attach 'globalwrecks.duckdb' as atlas (read_only)")
  assert.equal(count('atlas.globalwrecks','tier=1'),expected.tiers['1'])
  assert.equal(count('atlas.observations'),expected.observations)
  assert.equal(count('atlas.gallery g join atlas.observations o using(wreck_id,rid)'),expected.vignettes)
  assert.equal(count('atlas."column"'),6896)
  assert.equal(count('atlas.globalwrecks','has_complete_route'),expected.routes)
  if (mode==='core') {
    assert.equal(count('atlas.observations','not core_strict_open'),0)
  } else {
    const total = n('select sum(observed_count) n from atlas.ocean_r4')
    assert.ok(total>0)
    for (const r of [2,3]) assert.equal(n('select sum(observed_count) n from atlas.ocean_r'+r),total)
    assert.ok(count('atlas.ocean_r5','detect_prob between 0 and 1')>0)
  }
  con.close()
  db.reset()
  const bytes=new Uint8Array(load('wrecks.pmtiles'))
  const tiles=new PMTiles({getKey:()=>mode,getBytes:async(a,b)=>({data:bytes.slice(a,a+b).buffer})})
  const metadata=await tiles.getMetadata()
  assert.deepEqual(metadata.vector_layers.map(x=>x.id).sort(),['cemeteries','clusters','tier1','tier2','tier3'])
  assert.ok((await tiles.getZxy(0,0,0)).data.byteLength>0)
  console.log(mode,expected.entities,expected.routes,expected.vignettes,'OK')
}
async function run() {
  for (const mode of ['core','unified']) await check(process.argv[2]||'data/processed',mode)
}
run().catch(e=>{console.error(e.message.slice(0,400));process.exitCode=1})
