"use client";

import {useEffect,useState} from "react";
import {Users,Plus} from "lucide-react";
import {allergens,api,diets,Dish} from "../client";

type Menu={restaurant:string;items:Dish[]};

export default function Guest(){
  const [code,setCode]=useState("");
  const [diet,setDiet]=useState("veg");
  const [excluded,setExcluded]=useState<string[]>([]);
  const [menu,setMenu]=useState<Menu>();
  const [message,setMessage]=useState("");
  const [busy,setBusy]=useState(false);
  useEffect(()=>{
    const secret=location.hash.slice(1);
    if(/^[A-Za-z0-9_-]{43}$/.test(secret)) setCode(secret);
    else setMessage("This invitation is incomplete. Ask the host for a fresh link.");
  },[]);
  async function request(dish?:Dish){
    setBusy(true);setMessage("");
    const filters={code,diet,allergens:excluded};
    try{
      if(dish) {
        await api("group/menu","","POST",{...filters,dish_id:dish.id});
        setMessage("Added "+dish.name+" to the host’s cart.");
      }
      setMenu(await api<Menu>("group/menu","","POST",filters));
    }catch(e){setMessage(e instanceof Error?e.message:"Connection interrupted. Check with the host before retrying."); setMenu(undefined)}
    finally{setBusy(false)}
  }
  return <div className="shell"><main className="guest">
    <div className="eyebrow"><Users size={18}/> Twiggy Genie · Group order</div>
    <h1>{menu?.restaurant || "Join the table"}</h1>
    <p>Choose your own dishes. Only the host can review and place this simulated order.</p>
    <section className="panel">
      <label>Your diet <select value={diet} disabled={busy} onChange={e=>{setDiet(e.target.value);setMenu(undefined)}}>
        {Object.entries(diets).map(([k,v])=><option value={k} key={k}>{v}</option>)}
      </select></label>
      <fieldset disabled={busy}><legend>Exclude allergens from your choices</legend>
        {allergens.map(a=><label className="check" key={a}><input type="checkbox" checked={excluded.includes(a)}
          onChange={e=>{setExcluded(e.target.checked?[...excluded,a]:excluded.filter(x=>x!==a));setMenu(undefined)}}/>{a.replace("_"," ")}</label>)}
      </fieldset>
      <small>Your filters apply only to your additions. Tell the host about allergies before sharing food.</small>
      <button className="primary wide" disabled={busy||!code} onClick={()=>request()}>{menu?"Refresh menu":"Show eligible dishes"}</button>
    </section>
    <p role="status">{message}</p>
    {menu && !menu.items.length && <p>No more dishes fit the filters and remaining group budget.</p>}
    <div className="grid">{menu?.items.map(d=><article className="panel dish" key={d.id}>
      <small>{d.veg_type} · Spice {d.spice_level}/5</small><h3>{d.name}</h3>
      <small>{d.allergens.length?"Contains "+d.allergens.join(", "):"No allergens listed"}</small>
      <div className="between"><b>₹{d.price}</b><button className="outline" disabled={busy} onClick={()=>request(d)} aria-label={"Add "+d.name}><Plus size={15}/> Add</button></div>
    </article>)}</div>
  </main></div>;
}
