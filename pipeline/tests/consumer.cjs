// Local binary compatibility test for static consumers. No browser, network or UI.
const fs=require('node:fs')
const path=require('node:path')
const assert=require('node:assert/strict')
const wasm=require('@duckdb/duckdb-wasm/blocking')
const {PMTiles}=require('pmtiles')
const root='data/processed/core/'
const buf=name=>new Uint8Array(fs.readFileSync(path.join(root,name)))
async function run(){
  const dist=path.dirname(require.resolve('@duckdb/duckdb-wasm/blocking'))
  const db=await wasm.createDuckDB({mvp:{mainModule:path.join(dist,'duckdb-mvp.wasm')},eh:{mainModule:path.join(dist,'duckdb-eh.wasm')}},new wasm.VoidLogger(),wasm.NODE_RUNTIME)
  await db.instantiate()
  for(const name of ['globalwrecks.parquet','routes.parquet','ports.parquet','globalwrecks.duckdb'])db.registerFileBuffer(name,buf(name))
  db.registerFileBuffer('unlocated.parquet',buf('../satellites/unlocated.parquet'))
  db.registerFileBuffer('alaska_events.parquet',buf('../satellites/alaska_events.parquet'))
  const kinds={by3:'CC-BY-3.0',by4:'CC-BY-4.0',cc0:'CC0-1.0',pd_us:'PD-US',ogl_ca:'OGL-Canada'}
  for(const code of Object.keys(kinds)){
    const filename='documents_'+code+'.parquet'
    db.registerFileBuffer(filename,buf('../satellites/'+filename))
  }
  const con=db.connect()
  const n=query=>Number(con.query(query).get(0).n)
  const total=n("select count(*) n from read_parquet('globalwrecks.parquet')")
  const routes=n("select count(*) n from 'routes.parquet' r join 'globalwrecks.parquet' w using(wreck_id) join 'ports.parquet' p on r.origin_id=p.port_id")
  assert.ok(total>0 && routes>0)
  console.log('Parquet in Wasm',total,routes)
  const p=buf('wrecks.pmtiles')
  const archive=new PMTiles({getKey:()=>root+'wrecks.pmtiles',getBytes:async (a,b)=>({data:p.slice(a,a+b).buffer})})
  const meta=await archive.getMetadata()
  const first=await archive.getZxy(0,0,0)
  assert.equal(meta.vector_layers.length,5)
  assert.ok(first.data.byteLength>0)
  console.log('PMTiles v3',meta.vector_layers.map(x=>x.id))
  con.query("attach 'globalwrecks.duckdb' as atlas (read_only)")
  assert.equal(n('select count(*) n from atlas.globalwrecks'),total)
  assert.equal(n('select count(*) n from atlas.routes'),routes)
  console.log('DuckDB in Wasm',total,routes)
  const unlocated=n("select count(*) n from 'unlocated.parquet'")
  assert.equal(unlocated,JSON.parse(fs.readFileSync(path.join(root,'../manifest.json'))).files['satellites/unlocated.parquet'].rows)
  assert.equal(n("select count(*) n from 'unlocated.parquet' u join atlas.observations o using(rid)"),0)
  assert.ok(n("select count(*) n from 'unlocated.parquet' where source='WIID' and license='CC-BY-4.0' and status='unlocated'")>0)
  for(const side of ['origin','destination']){
    assert.equal(n("select count(*) n from 'unlocated.parquet' u left join atlas.ports p on u."+side+"_id=p.port_id where u."+side+"_id is not null and p.port_id is null"),0)
  }
  console.log('Documentary records without positions',unlocated)
  const events=n("select count(distinct rid) n from 'alaska_events.parquet'")
  assert.equal(events,JSON.parse(fs.readFileSync(path.join(root,'../manifest.json'))).files['satellites/alaska_events.parquet'].rows)
  assert.equal(n("select count(*) n from 'alaska_events.parquet' a join atlas.observations o using(rid)"),0)
  assert.equal(n("select count(*) n from 'alaska_events.parquet' where source='BOEM_AK' and license='PD-US' and page between 1 and end_page and end_page<=609 and event_year between 1729 and 2000 and (year_built is null or year_built<=event_year)"),events)
  console.log('Alaska historical incidents',events)
  const manifest=JSON.parse(fs.readFileSync(path.join(root,'../manifest.json')))
  assert.equal(manifest.release,'research_preview')
  assert.equal(manifest.public_release_approved,false)
  assert.equal(manifest.navigation,false)
  const inventory=manifest.files
  let references=0
  for(const [code,license] of Object.entries(kinds)){
    const filename='documents_'+code+'.parquet'
    const count=n("select count(distinct doc_id) n from '"+filename+"' where license='"+license+"' and length(credit)>0 and starts_with(terms,'https://') and length(text_sha256)=64")
    assert.equal(count,inventory['satellites/'+filename].rows)
    references+=count
  }
  console.log('References by licence',references)
  const ocean=n("select sum(observed_count) n from atlas.ocean_r4")
  assert.ok(ocean>0 && ocean<=total)
  for (const res of [2,3]) assert.equal(n("select sum(observed_count) n from atlas.ocean_r"+res),ocean)
  assert.ok(n("select count(*) n from atlas.ocean_r5 where detect_prob between 0 and 1")>0)
  assert.equal(n("select count(*) n from atlas.gallery g join atlas.observations o using(rid,wreck_id)"),n("select count(*) n from atlas.gallery"))
  const good=n("select count(*) n from atlas.gallery where not partial_coverage")
  assert.equal(n("select count(*) n from atlas.observed_reference_r4 r join atlas.ocean_r4 o using(h3) where r.observed_count=o.observed_count and r.fold between 0 and 4 and r.both_presence_oof between 0 and 1 and r.naive_presence_oof between 0 and 1"),n("select count(*) n from atlas.ocean_r4"))
  assert.ok(good>0)
  assert.equal(n("select count(*) n from atlas.gallery where partial_coverage <> (coverage < 0.5)"),0)
  assert.equal(n("select count(*) n from atlas.routes r join atlas.ports a on a.port_id=r.origin_id join atlas.ports b on b.port_id=r.destination_id where b.port_id<>a.port_id"),routes)
  console.log("Spatial layers in Wasm",ocean,"previews at least half measured",good)
  con.close()
  db.reset()
}
run().catch(e=>{console.error(e.message.slice(0,600));process.exitCode=1})
