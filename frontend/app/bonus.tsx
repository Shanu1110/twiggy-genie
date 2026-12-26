import {useEffect,useRef,useState} from "react";
import {Mic,Square,Volume2,VolumeX,Users,CloudSun,Sunrise,Copy} from "lucide-react";
import {api,Store,Cart} from "./client";

type Recognizer={lang:string; onresult:(e:{results:ArrayLike<ArrayLike<{transcript:string}>>})=>void;
  onerror:(e:{error:string})=>void;onend:()=>void; start:()=>void;stop:()=>void;abort:()=>void};
type Engine=new()=>Recognizer;

export function Voice({setInput,busy,read,setRead}:{setInput:(s:string)=>void;busy:boolean;read:boolean;setRead:(v:boolean)=>void}){
  const mic=useRef<Recognizer|null>(null);
  const [listening,listen]=useState(false);
  const [notice,note]=useState("");
  useEffect(()=>()=>{mic.current?.abort();window.speechSynthesis?.cancel()},[]);
  function record(){
    if(listening){mic.current?.stop();return}
    const browser=window as Window & {SpeechRecognition?:Engine;webkitSpeechRecognition?:Engine};
    const Recognition=browser.SpeechRecognition||browser.webkitSpeechRecognition;
    if(!Recognition){note("Voice input unavailable here. Try Chrome over HTTPS or type instead.");return}
    window.speechSynthesis?.cancel();
    try{
      const r=new Recognition();
      r.lang="en-IN";mic.current=r;
      r.onresult=e=>{setInput(e.results[0][0].transcript.slice(0,800));note("Check the text, then press Send.")};
      r.onerror=e=>note(e.error==="not-allowed"?"Microphone blocked. Allow access or type instead.":"No speech captured. Try again or type.");
      r.onend=()=>listen(false);
      r.start();listen(true);note("Listening…");
    }catch{listen(false);note("Voice input unavailable. Please type.")}
  }
  return <div className="voice">
    <button type="button" disabled={busy} aria-label={listening?"Stop listening":"Speak order"} className="icon" onClick={record}>{listening?<Square/>:<Mic/>}</button>
    <button type="button" className="icon" aria-pressed={read} aria-label="Read replies aloud" onClick={()=>{
      if(!window.speechSynthesis){note("Speech output unavailable.");return}
      window.speechSynthesis.cancel();setRead(!read);note(read?"Voice off":"Genie will read replies aloud.");
    }}>{read?<Volume2/>:<VolumeX/>}</button>
    {notice && <small role="status" onClick={()=>note("")}>{notice}</small>}
  </div>;
}

export function Group({token,cart,busy,onUpdate}:{token:string;cart:Cart;busy:boolean;onUpdate:(c:Cart)=>void}){
  const [link,setLink]=useState("");
  const [activeExpiry,setActiveExpiry]=useState<number|null>(null);
  const [message,setMessage]=useState("");
  const [working,setWorking]=useState(false);
  const current=useRef({onUpdate,busy,cart});
  current.current={onUpdate,busy,cart};
  useEffect(()=>{
    if(!cart.items.length){setLink("");setActiveExpiry(null);setMessage("");return}
    let cancelled=false;
    api<{active:boolean;expires:number|null}>("group",token)
      .then(s=>{if(!cancelled && s.active && s.expires) setActiveExpiry(s.expires)})
      .catch(()=>{});
    const tick=window.setInterval(async()=>{
      if(current.current.busy || document.hidden) return;
      const before=current.current.cart;
      try{
        const next=await api<Cart>("cart",token);
        if(!current.current.busy && before===current.current.cart && JSON.stringify(next.items)!==JSON.stringify(before.items)){
          current.current.onUpdate(next);setMessage("Cart changed. Review the new total.");
        }
      }catch{setMessage("Cart sync paused. Check your cart before confirming.")}
    },4000);
    return ()=>{cancelled=true;clearInterval(tick)};
  },[token,cart.restaurant_id]);
  async function share(create:boolean){
    setWorking(true);
    try{
      const result=await api<{code?:string;expires?:number}>("group",token,create?"POST":"DELETE");
      setLink(create && result.code?location.origin+"/join#"+result.code:"");
      setActiveExpiry(create && result.expires?result.expires:null);
      setMessage(create?"Link ready. Only share it with friends.":"Invitations closed.");
    }catch(e){setMessage(e instanceof Error?e.message:"Try again.")}
    finally{setWorking(false)}
  }
  if(!cart.items.length)return null;
  const minsLeft=activeExpiry?Math.max(1,Math.ceil((activeExpiry-Math.floor(Date.now()/1000))/60)):null;
  return <section className="panel group">
    <strong><Users size={16}/> Group order</strong>
    <small>{minsLeft && !link?`Active invite expires in ~${minsLeft} min. Replace link to get a fresh URL.`:"Anyone with the link can add dishes here for 30 minutes. Only you can check out."}</small>
    {link && <><input readOnly aria-label="Invitation link" value={link} onFocus={e=>e.target.select()}/>
      <button className="outline" onClick={async()=>{try{await navigator.clipboard.writeText(link);setMessage("Link copied.")}catch{setMessage("Select and copy the link above.")}}}><Copy size={14}/> Copy link</button></>}
    <div className="between">
      <button disabled={working||busy} className="link" onClick={()=>share(true)}>{link||activeExpiry?"Replace link":"Create invite"}</button>
      <button disabled={working||busy} className="link" onClick={()=>share(false)}>Stop sharing</button>
    </div>
    <small role="status">{message}</small>
  </section>;
}

const cityCentres:Record<string,[number,number]>={
  Bengaluru:[12.968,77.587],Mumbai:[19.059,72.878],Delhi:[28.622,77.215],
  Chennai:[13.069,80.275],Hyderabad:[17.389,78.48],Pune:[18.512,73.874],
};
type Weather={celsius:number;rain_mm:number;unavailable?:boolean;source?:string};
async function fetchClientWeather(city:string):Promise<Weather>{
  const coords=cityCentres[city];
  if(!coords)return {unavailable:true,celsius:0,rain_mm:0};
  const url="https://api.open-meteo.com/v1/forecast?latitude="+coords[0]+"&longitude="+coords[1]+"&current=temperature_2m,precipitation";
  const res=await fetch(url,{signal:AbortSignal.timeout(6000)});
  if(!res.ok)throw new Error("weather unavailable");
  const cur=(await res.json())?.current;
  const celsius=Number(cur?.temperature_2m),rain_mm=Number(cur?.precipitation);
  if(!Number.isFinite(celsius)||!Number.isFinite(rain_mm))throw new Error("invalid weather");
  return {celsius,rain_mm,source:"Open-Meteo"};
}
export function Picks({stores,city,add,busy}:{stores:Store[];city:string;add:(id:string)=>void;busy:boolean}){
  const [hour,setHour]=useState<number>();
  const [weather,setWeather]=useState<Weather>();
  const [loading,setLoading]=useState(false);
  useEffect(()=>{
    const now=()=>setHour(Number(new Intl.DateTimeFormat("en-GB",{hour:"2-digit",timeZone:"Asia/Kolkata",hourCycle:"h23"}).format(new Date())));
    now();const id=setInterval(now,60000);return ()=>clearInterval(id);
  },[]);
  if(hour===undefined)return null;
  const [label,match]=weather && !weather.unavailable && (weather.rain_mm>0||weather.celsius<18)
    ? ["Something warm",/sambar|khichdi|makhani|curry|masala|paratha/i] as const
    :weather && !weather.unavailable && weather.celsius>=32 ? ["Hot day picks",/salad|chaat|custard|rasmalai|bowl/i] as const
    :hour>=5&&hour<11?["Breakfast",/idli|dosa|upma|paratha/i] as const
    :hour>=11&&hour<16?["Lunch",/biryani|bowl|rice|khichdi/i] as const
    :hour>=16&&hour<19?["Evening snacks",/chaat|puri|pav|roll|vada/i] as const
    :hour>=19&&hour<23?["Dinner",/paneer|masala|biryani|dal|chicken/i] as const
    :["Late night",/salad|khichdi|idli|bowl|dosa/i] as const;
  const choices=stores.flatMap(s=>(s.items||[]).map(d=>({d,s}))).filter(x=>match.test(x.d.name))
    .sort((a,b)=>b.s.rating-a.s.rating||a.d.price-b.d.price);
  const pick=choices[0];
  return <section className="panel picks">
    <div className="between"><strong><Sunrise size={17}/>{label} · IST</strong>
      <button className="link" disabled={loading} onClick={async()=>{
        setLoading(true);
        try{
          let next=await api<Weather>("weather/"+city,"");
          if(next.unavailable) next=await fetchClientWeather(city);
          setWeather(next);
        }catch{setWeather({unavailable:true,celsius:0,rain_mm:0})}finally{setLoading(false)}
      }}><CloudSun size={16}/>{loading?"Checking…":"Use weather"}</button></div>
    {weather && <small>{weather.unavailable?"Weather unavailable. Using local time.":city+" · "+weather.celsius+"°C · "+(weather.rain_mm>0?"Rain":"Dry")+" · "}{!weather.unavailable && <a href={weather.source==="MET Norway"?"https://www.met.no/en":"https://open-meteo.com/"} target="_blank" rel="noreferrer">{weather.source||"Open-Meteo"}</a>}</small>}
    {pick?<div className="between"><div><b>{pick.d.name}</b><small>{pick.s.name} · {pick.d.eta_minutes} min · {pick.d.allergens.length?"Contains "+pick.d.allergens.join(", "):"No allergens listed"}</small></div>
      <button className="outline" disabled={busy} onClick={()=>add(pick.d.id)}>Add ₹{pick.d.price}</button></div>:<p>No matching pick. Try the full menu.</p>}
  </section>;
}
