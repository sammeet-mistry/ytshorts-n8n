import React, { useEffect, useState } from "react";
import { ArrowDownToLine, Eye, LoaderCircle, RefreshCw } from "lucide-react";
import { getCollectionOptions, previewCollection, runFilteredCollection } from "./services/api";

export default function CollectionStudio({ onComplete }) {
  const [options,setOptions]=useState(null);
  const [publishers,setPublishers]=useState([]);
  const [region,setRegion]=useState("All India");
  const [mode,setMode]=useState("state_only");
  const [categories,setCategories]=useState([]);
  const [hours,setHours]=useState(24);
  const [busy,setBusy]=useState("");
  const [preview,setPreview]=useState(null);
  const [result,setResult]=useState(null);
  const [error,setError]=useState("");

  useEffect(()=>{ getCollectionOptions().then(data=>{setOptions(data);setPublishers(data.default.publishers);}).catch(e=>setError(e.message)); },[]);
  const toggle=(value,list,setter)=>setter(list.includes(value)?list.filter(x=>x!==value):[...list,value]);
  const payload={publishers,region,geography_mode:mode,categories,window_hours:Number(hours)};
  async function doPreview(){
    setBusy("preview");setError("");setResult(null);
    try{setPreview(await previewCollection(payload));}catch(e){setError(e.message);}finally{setBusy("");}
  }
  async function doCollect(){
    setBusy("collect");setError("");setResult(null);
    try{const data=await runFilteredCollection(payload);setResult(data);onComplete?.();}catch(e){setError(e.message);}finally{setBusy("");}
  }
  if(!options && !error) return <div className="panel"><LoaderCircle className="spin"/> Loading collection settings…</div>;
  return <div className="collection-studio">
    <div className="welcome-row"><div><div className="eyebrow">CONTROLLED DISCOVERY</div><h2>Collection Studio</h2><p>Choose exactly which publishers and regions enter your newsroom.</p></div></div>
    {error && <div className="alert alert-error">{error}</div>}
    {options && <>
      <section className="panel collection-panel">
        <div className="panel-heading"><div><h3>1. Publishers</h3><p>Only selected publisher feeds will be requested.</p></div>
          <button className="text-button" onClick={()=>setPublishers(options.publishers)} type="button">Select all</button>
        </div>
        <div className="collection-choice-grid">
          {options.publishers.map(name=><label className="collection-choice" key={name}><input type="checkbox" checked={publishers.includes(name)} onChange={()=>toggle(name,publishers,setPublishers)}/><span>{name}</span></label>)}
        </div>
      </section>
      <section className="panel collection-panel">
        <div className="panel-heading"><div><h3>2. Geography</h3><p>Classification is based on the event, not the publisher's location.</p></div></div>
        <label className="collection-field">State / Union Territory
          <select value={region} onChange={e=>setRegion(e.target.value)}>
            {options.regions.map(item=><option key={item} value={item}>{item}</option>)}
          </select>
        </label>
        {region!=="All India" && <label className="collection-field">Include national stories
          <select value={mode} onChange={e=>setMode(e.target.value)}>
            <option value="state_only">State-specific only</option>
            <option value="state_plus_national">State + relevant national news</option>
          </select>
        </label>}
      </section>
      <section className="panel collection-panel">
        <div className="panel-heading"><div><h3>3. Categories</h3><p>Leave all unchecked to include every category.</p></div>
          <button className="text-button" type="button" onClick={()=>setCategories([])}>Clear</button>
        </div>
        <div className="collection-choice-grid">
          {options.categories.map(item=><label className="collection-choice" key={item}><input type="checkbox" checked={categories.includes(item)} onChange={()=>toggle(item,categories,setCategories)}/><span>{item}</span></label>)}
        </div>
      </section>
      <section className="panel collection-panel">
        <h3>4. Time window</h3>
        <label className="collection-field">Collect articles published or updated within
          <select value={hours} onChange={e=>setHours(e.target.value)}>{options.time_windows.map(value=><option key={value} value={value}>{value===168?"7 days":value+" hours"}</option>)}</select>
        </label>
      </section>
      <div className="collection-actions">
        <button className="button button-secondary" disabled={!!busy||publishers.length===0} onClick={doPreview}><Eye size={16}/>{busy==="preview"?"Checking…":"Preview sources"}</button>
        <button className="button button-primary" disabled={!!busy||publishers.length===0} onClick={doCollect}>{busy==="collect"?<LoaderCircle className="spin" size={16}/>:<ArrowDownToLine size={16}/>}Collect matching news</button>
      </div>
      {preview && <div className="panel collection-result"><h3>Preview</h3><strong>{preview.articles_discovered} articles discovered</strong><p>{preview.note}</p></div>}
      {result && <div className="panel collection-result"><h3>Collection completed</h3><div className="collection-metrics"><span><b>{result.saved}</b> saved</span><span><b>{result.filtered_out}</b> filtered out</span><span><b>{result.duplicates_skipped}</b> duplicates</span><span><b>{result.flagged_for_location_review}</b> need location review</span></div><p>{result.message}</p><h4>Publisher results</h4>{Object.entries(result.publisher_results||{}).map(([name,data])=><p key={name}>{name}: {data.saved} saved / {data.discovered} discovered</p>)}</div>}
    </>}
  </div>;
}
