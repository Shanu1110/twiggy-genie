import {useState} from "react";
import {MapPin, ShieldCheck} from "lucide-react";
import {Profile, allergens, cities, diets} from "./client";

export type Mode = "login"|"signup"|"demo"|"profile";
export function Account({profile, mode, setMode, submit, busy, logout, hasItems}:{
  profile:Profile; mode:Mode; setMode:(m:Mode)=>void; busy:boolean; hasItems:boolean;
  logout:()=>void; submit:(data:FormData)=>void
}) {
  const [city,setCity]=useState(profile.city);
  const signing=mode==="login" || mode==="signup";
  return <form onSubmit={e=>{e.preventDefault();submit(new FormData(e.currentTarget))}}>
    <div className="eyebrow"><ShieldCheck size={16}/> Simulated delivery</div>
    <h2 id="dialog-title">{{login:"Welcome back",signup:"Create an account",demo:"Try a demo order",profile:"Delivery profile"}[mode]}</h2>
    {mode!=="profile" && <div className="tabs">{(["demo","signup","login"] as Mode[]).map((m,i)=>
      <button type="button" key={m} aria-pressed={mode===m} onClick={()=>setMode(m)}>{["Demo","Sign up","Sign in"][i]}</button>)}</div>}
    {signing && <>
      <label>Email<input type="email" autoComplete="email" required name="email"/></label>
      <label>Password<input type="password" minLength={10} maxLength={128} autoComplete={mode==="login"?"current-password":"new-password"} required name="password" placeholder="At least 10 characters"/></label>
    </>}
    {mode!=="login" && <>
      {mode==="demo" && <p>Explore with a private two-hour session. No payment or real delivery.</p>}
      <div className="row"><label>City<select name="city" value={city} onChange={e=>setCity(e.target.value)}>{cities.map(c=><option key={c}>{c}</option>)}</select></label>
      <label>Budget (₹)<input type="number" min="1" max="100000" required name="budget" defaultValue={profile.budget}/></label></div>
      <label>Delivery address<input required name="address" maxLength={250} defaultValue={profile.address}/></label>
      <details><summary><MapPin size={15}/> Delivery coordinates (optional)</summary>
      <div key={city} className="row">{(["lat","lng"] as const).map(k=><label key={k}>{k==="lat"?"Latitude":"Longitude"}<input type="number" step="any" name={k} defaultValue={city===profile.city?profile[k]??"":""}/></label>)}</div></details>
      <small>Without coordinates, travel time uses the city centre.</small>
      <label>Diet<select name="diet" defaultValue={profile.diet}>{Object.entries(diets).map(([key,v])=><option key={key} value={key}>{v}</option>)}</select></label>
      <fieldset><legend>Exclude allergens</legend>{allergens.map(a=><label className="check" key={a}><input name="allergens" type="checkbox" value={a} defaultChecked={profile.allergens.includes(a)}/>{a.replace("_"," ")}</label>)}</fieldset>
      {hasItems && <p>Changing your profile clears the current cart and preview.</p>}
    </>}
    <button className="primary wide" disabled={busy}>{busy?"Working…":{login:"Sign in",signup:"Create account",demo:"Start demo",profile:"Save changes"}[mode]}</button>
    {mode==="profile" && <button type="button" className="wide link" disabled={busy} onClick={logout}>Sign out</button>}
  </form>;
}
