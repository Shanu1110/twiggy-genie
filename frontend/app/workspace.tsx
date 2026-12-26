"use client";

import {useEffect,useRef,useState} from "react";
import {ArrowUp,ArrowUpRight,Check,CircleUserRound,Clock3,Compass,Flame,History,Leaf,MapPin,MessageCircle,Moon,Settings2,ShieldCheck,ShoppingBag,Sparkles,Sun,Wallet,X} from "lucide-react";
import {api,request,events,diets,initialProfile,empty,Cart,Profile,Store,Order,Reply,Step} from "./client";
import {Voice,Group,Picks} from "./bonus";
import {Account,Mode} from "./profile";
import {Basket,Explorer,Tracking} from "./panels";

type Tab="Genie"|"Explore"|"Orders";
type Message={user?:boolean;text:string;tools?:Step[];kind?:string;cart?:Cart;usage?:Reply["usage"]};

function InferenceLabel({usage}:{usage:Reply["usage"]}) {
  if (!usage) return null;
  if (usage.mode==="fallback") {
    const limited = usage.fallback_reason==="HTTP 429" || usage.fallback_reason?.endsWith("Limit");
    return <small>{limited?"AI request limit reached":"AI unavailable"} · Using local rules</small>;
  }
  if (usage.mode==="rules") return <small>Local rules</small>;
  if (usage.mode==="gemini") return <small>Google · {usage.model} (backup)</small>;
  if (usage.mode==="openrouter") return <small>OpenRouter · {usage.model} (free backup)</small>;
  if (usage.mode!=="groq" && usage.mode!=="groq_agent") return null;
  return <small>Groq · {usage.model?.split("/").pop()}{usage.backup?" (backup)":""}</small>;
}
const nav = {Genie:MessageCircle,Explore:Compass,Orders:History};
const prompts = [
  ["Something spicy","Spicy vegetarian food under ₹300"],
  ["A lighter lunch","Get me a light Jain lunch"],
  ["Try Hinglish","Veg khana 30 min mein chahiye"]
];
const key="twiggy.session";
const terminal=(o:Order)=>["CANCELLED","DELIVERED"].includes(o.status);
const describe=(e:unknown)=>e instanceof Error?e.message:"Please retry.";

export default function Workspace({initial,city,restaurant}:{initial:Store[];city:string;restaurant:string}) {
  const [profile,setProfile]=useState(initialProfile(city));
  const [token,setToken]=useState("");
  const [dark,setDark]=useState(false);
  const [mode,setMode]=useState<Mode>("demo");
  const [tab,setTab]=useState<Tab>(restaurant?"Explore":"Genie");
  const [stores,setStores]=useState(initial);
  const [selected,setSelected]=useState(restaurant);
  const [cart,setCart]=useState<Cart>(empty);
  const [orders,setOrders]=useState<Order[]>([]);
  const [messages,setMessages]=useState<Message[]>([]);
  const [pending,setPending]=useState("");
  const [steps,setSteps]=useState<Step[]>([]);
  const [partial,setPartial]=useState("");
  const [read,setRead]=useState(false);
  const [input,setInput]=useState("");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [toast,setToast]=useState("");
  const [drawer,setDrawer]=useState(false);
  const dialog=useRef<HTMLDialogElement>(null);
  const bottom=useRef<HTMLDivElement>(null);
  const toastTimer=useRef<number|undefined>(undefined);
  const action=useRef(false);

  function notify(text:string){
    setToast(text);
    if(toastTimer.current)window.clearTimeout(toastTimer.current);
    toastTimer.current=window.setTimeout(()=>setToast(""),2600);
  }
  function modal(next:Mode) {
    if(action.current) return;
    setMode(next);setError("");setDrawer(false);dialog.current?.showModal();
  }
  function reset() {
    window.speechSynthesis?.cancel();setRead(false);
    sessionStorage.removeItem(key); setToken("");setProfile(initialProfile(city));
    setMessages([]);setOrders([]);setCart(empty);setStores(initial);setPending("");
    setTab("Genie");setSelected("");setDrawer(false);setInput("");dialog.current?.close();
  }
  async function run(fn:()=>Promise<void>) {
    if(action.current) return;
    action.current=true;setBusy(true);setError("");
    try {await fn()} catch(e) {setError(describe(e))}
    finally {action.current=false;setBusy(false);setSteps([]);setPartial("")}
  }
  async function hydrate(t:string) {
    const [p,c,s,o]=await Promise.all([api<Profile>("profile",t),api<Cart>("cart",t),
      api<Store[]>("search",t),api<Order[]>("orders",t)]);
    setProfile(p);setStores(s);setOrders(o);setCart(c);setToken(t);
    sessionStorage.setItem(key,t);setPending("");setSelected("");setMessages([]);
  }
  useEffect(()=>{
    const expired=()=>{reset();setError("Session expired. Sign in again.")};
    window.addEventListener("session-expired",expired);
    setDark(localStorage.getItem("twiggy.theme")==="dark");
    const t=sessionStorage.getItem(key);
    if(t) void run(async()=>{await hydrate(t)});
    return ()=>{
      window.removeEventListener("session-expired",expired);
      if(toastTimer.current)window.clearTimeout(toastTimer.current);
    };
  },[]);
  useEffect(()=>{
    if(tab==="Genie" && messages.length) bottom.current?.scrollIntoView({block:"nearest"});
  },[messages,steps,partial,tab]);
  useEffect(()=>{
    if(!drawer) return;
    const escape=(e:KeyboardEvent)=>{if(e.key==="Escape") setDrawer(false)};
    window.addEventListener("keydown",escape);
    return ()=>window.removeEventListener("keydown",escape);
  },[drawer]);
  const liveIds=orders.filter(o=>!terminal(o)).map(o=>o.order_id).join(",");
  useEffect(()=>{
    if(!token || !liveIds) return;
    const controller=new AbortController();
    const update=(item:Order)=>setOrders(prev=>prev.map(o=>o.order_id===item.order_id?item:o));
    async function watch(id:string) {
      let lastFrame=Date.now();
      const fallback=window.setInterval(async()=>{
        if(controller.signal.aborted || Date.now()-lastFrame<9000) return;
        try {
          const fresh=await api<Order>("orders/"+id,token,"GET",undefined,controller.signal);
          if(!controller.signal.aborted) update(fresh);
        } catch {if(!controller.signal.aborted) setError("Tracking interrupted. Reconnecting…")}
      },6000);
      controller.signal.addEventListener("abort",()=>clearInterval(fallback),{once:true});
      while(!controller.signal.aborted) {
        try {
          const res=await request("orders/"+id+"/events",token,"GET",undefined,controller.signal);
          await events(res,(event,item)=>{
            lastFrame=Date.now();
            if(event==="message" && !controller.signal.aborted) update(item);
          });
        } catch {
          if(controller.signal.aborted) return;
          try {update(await api<Order>("orders/"+id,token,"GET",undefined,controller.signal))}
          catch {if(!controller.signal.aborted) setError("Live tracking interrupted. Reconnecting…")}
        }
        await new Promise(r=>setTimeout(r,5000));
      }
    }
    liveIds.split(",").forEach(id=>void watch(id));
    return ()=>controller.abort();
  },[token,liveIds]);

  function submit(data:FormData) {
    void run(async()=>{
      const value=(k:string)=>String(data.get(k)??"").trim();
      const p={city:value("city"),diet:value("diet"),budget:Number(value("budget")),
        address:value("address"),allergens:data.getAll("allergens"),
        lat:value("lat")?Number(value("lat")):null,lng:value("lng")?Number(value("lng")):null};
      let t=token;
      if(mode==="profile") await api("profile",token,"PUT",p);
      else {
        const credentials={email:value("email"),password:data.get("password")};
        const body=mode==="demo"?p:mode==="login"?credentials:{...credentials,profile:p};
        t=(await api<{token:string}>(mode==="demo"?"eval/token":"auth/"+mode,"","POST",body)).token;
      }
      await hydrate(t);dialog.current?.close();
      if(mode!=="profile") setTab("Genie");
    });
  }
  function openTab(v:Tab) {
    if(v==="Orders" && !token) return modal("login");
    setDrawer(false);setTab(v);setSelected("");setError("");
    if(v==="Orders") void run(async()=>setOrders(await api<Order[]>("orders",token)));
    if(v==="Explore" && !stores.length) void run(async()=>setStores(await api<Store[]>(token?"search":"restaurants?city="+profile.city,token)));
  }
  function choose(id:string) {
    if(!id || token) return setSelected(id);
    void run(async()=>{
      const menu=await api<{items:Store["items"]}>("restaurants/"+id+"/menu","");
      setStores(prev=>prev.map(s=>s.id===id?{...s,items:menu.items}:s));setSelected(id);
    });
  }
  function change(id:string,quantity?:number) {
    if(!token) return modal("demo");
    void run(async()=>{
      const c=quantity===undefined ? await api<Cart>("cart/items",token,"POST",{dish_id:id}) :
        await api<Cart>("cart/items/"+id,token,quantity?"PUT":"DELETE",quantity?{quantity}:undefined);
      setCart(c);setPending("");
      if(quantity===undefined){
        const added=c.items.find(i=>i.dish_id===id);
        if(added) notify("Added "+added.name+" · ₹"+c.total);
        if(window.matchMedia("(max-width: 800px)").matches) setDrawer(true);
      }
    });
  }
  function clearAll() {
    if(!token) return;
    void run(async()=>{
      const c=await api<Cart>("cart",token,"DELETE");
      setCart(c);setPending("");notify("Cart cleared");
    });
  }
  function send(text:string) {
    if(!text.trim() || busy) return;
    if(!token) {setInput(text);modal("demo");return}
    setDrawer(false);setTab("Genie");setInput("");setPending("");
    setMessages(prev=>[...prev,{user:true,text}]);
    void run(async()=>{
      const response=await request("chat/stream",token,"POST",{message:text.trim()});
      let complete=false;
      await events(response,(name,value)=>{
        if(name==="error") throw new Error(value.detail);
        if(name==="tool_start") setSteps(prev=>[...prev,value]);
        if(name==="tool_end") setSteps(prev=>[...prev.slice(0,-1),value]);
        if(name==="delta") setPartial(prev=>prev+value.text);
        if(name==="result") {
          complete=true;
          const r:Reply=value;
          if(read && window.speechSynthesis && window.SpeechSynthesisUtterance){
            const speech=new SpeechSynthesisUtterance(r.reply);
            speech.lang="en-IN";
            window.speechSynthesis.cancel();
            window.speechSynthesis.speak(speech);
          }
          if(r.kind==="preview" || r.kind==="confirm_again") setPending(r.kind);
          if(r.cart) setCart(r.cart);
          if(r.order) {
            const order=r.order;
            setOrders(prev=>[order,...prev.filter(o=>o.order_id!==order.order_id)]);
            if(r.kind==="placed") setCart(empty);
          }
          setMessages(prev=>[...prev,{text:r.reply,kind:r.kind,tools:r.tools,cart:r.cart,usage:r.usage}]);
          setSteps([]);setPartial("");
        }
      });
      if(!complete) throw new Error("Connection interrupted. Check your orders before trying again.");
      setCart(await api<Cart>("cart",token));
    });
  }
  function cancel(o:Order) {
    void run(async()=>{
      const result=await api<Order>("orders/"+o.order_id+"/cancel",token,"POST");
      setOrders(prev=>prev.map(x=>x.order_id===o.order_id?result:x));
      notify("Order cancelled");
    });
  }
  const active=stores.find(s=>s.id===selected);
  const cartStoreName=stores.find(s=>s.id===cart.restaurant_id)?.name;
  const latest=orders[0];
  const usual=orders.find(o=>o.status!=="CANCELLED" && o.items.length>0);
  const notice=error && <p role="alert" className="error">{error}</p>;
  const ready=!!token;
  const lastMsg=messages.at(-1);
  const lastPreviewIdx=pending ? messages.reduce((acc,m,i)=>m.kind==="preview"||m.kind==="confirm_again"?i:acc,-1) : -1;
  const followups=pending
    ? ["Make it two","Something less spicy","Clear cart"]
    : lastMsg?.kind==="alternative"
      ? ["Try alternative","Something spicy under 300","Clear cart"]
      : [];
  return <div className={"shell"+(dark?" dark":"")}>
    <header><div className="wrap bar">
      <button className="brand" onClick={()=>openTab("Genie")}><span><Sparkles size={20}/></span>twiggy <i>genie</i></button>
      <nav>{(Object.keys(nav) as Tab[]).map(n=>{
        const Icon=nav[n];return <button key={n} aria-current={tab===n?"page":undefined} onClick={()=>openTab(n)}><Icon size={17}/>{n}</button>
      })}</nav>
      <div className="actions">
        <button className="loc-pill" onClick={()=>modal(ready?"profile":"demo")}>
          <MapPin size={15}/><span>{profile.city}</span>{ready && <em className="num">· ₹{profile.budget}</em>}<Settings2 size={13}/>
        </button>
        <button className="icon" aria-label="Toggle theme" onClick={()=>{localStorage.setItem("twiggy.theme",dark?"light":"dark");setDark(!dark)}}>{dark?<Sun/>:<Moon/>}</button>
        <button className="icon mobile" aria-label="Open cart" onClick={()=>setDrawer(true)}><ShoppingBag/>{cart.items.length>0 && <b className="num">{cart.items.length}</b>}</button>
        <button className="outline" disabled={busy} onClick={()=>modal(ready?"profile":"login")}><CircleUserRound size={17}/>{ready?"Profile":"Sign in"}</button>
      </div>
    </div></header>
    <main className="wrap">
      <section className="main">
        {!drawer && !dialog.current?.open && notice}
        {tab==="Explore"?<Explorer key={selected} stores={stores} selected={active} choose={choose} add={id=>change(id)} ready={ready} busy={busy}/>:
        tab==="Orders"?<div className="history"><h1>Your orders</h1>
          {!orders.length && <p>No orders yet. Ask Genie to find your first meal.</p>}
          {orders.map(o=><Tracking key={o.order_id} order={o} cancel={()=>cancel(o)} busy={busy}/>)}</div>:
        <>
          {!messages.length?<div className="intro">
            <section className="hero">
              <div className="eyebrow"><Sparkles size={14}/> Twiggy Genie</div>
              <h1>What are you<br/><em>craving?</em></h1>
              <p>Tell me your budget, your cravings and what to leave out.</p>
              <button className="coral" onClick={()=>ready?openTab("Explore"):modal("demo")}>{ready?"Explore menus":"Try a demo order"} <ArrowUpRight size={17}/></button>
              <div className="art" aria-hidden="true"><div className="orbit"/><div className="plate"><div className="rice"/><div className="curry"/><div className="dal"/><div className="roti"/><div className="chutney"/><div className="lime"/></div></div>
            </section>
            {ready && !cart.items.length && <div className={"quick-row"+(usual?" two":"")}>
              {usual && <section className="panel usual">
                <div className="between">
                  <div><strong><History size={16}/> Your usual</strong>
                    <small className="num">{usual.items.map(i=>i.quantity+" × "+i.name).join(", ")} · ₹{usual.total}</small></div>
                  <button className="outline" disabled={busy} onClick={()=>send("my usual")}>Reorder <ArrowUpRight size={15}/></button>
                </div>
              </section>}
              <Picks key={profile.city} city={profile.city} stores={stores} busy={busy} add={change}/>
            </div>}
            <h3>Try asking Genie</h3><div className="prompts">
              {prompts.map(([title,query],i)=>{const Icon=[Flame,Leaf,Clock3][i];return <button className={"panel tint"+i} key={title} onClick={()=>send(query)} disabled={busy}><span className="between"><Icon size={20}/><ArrowUpRight size={16}/></span><strong>{title}</strong><small>{query}</small></button>})}
            </div>
          </div>:<div className="conversation" aria-live="polite">
            {messages.map((m,i)=>{
              const isPreview=(m.kind==="preview"||m.kind==="confirm_again") && m.cart && m.cart.items.length>0;
              const showApprove=isPreview && i===lastPreviewIdx;
              const previewStore=m.cart?.restaurant_id ? stores.find(s=>s.id===m.cart!.restaurant_id)?.name : undefined;
              return <div key={i} data-kind={m.kind} className={m.user?"mine":"theirs"}>
                {!m.user && <b><Sparkles size={15}/> Genie</b>}
                {isPreview ? <div className="receipt">
                  <div className="between">
                    <strong>{previewStore || "Order preview"}</strong>
                    <span className="eta-pill num"><Clock3 size={12}/> {m.cart!.eta_minutes} min</span>
                  </div>
                  {m.kind==="confirm_again" && <p className="confirm-warn">Total exceeds ₹2,000 — please confirm again.</p>}
                  <div className="receipt-items">
                    {m.cart!.items.map(item=><div className="between" key={item.dish_id}>
                      <span>{item.quantity} × {item.name}
                        {item.allergens.length > 0 && <small style={{display:"block"}}>
                          Contains {item.allergens.map(label=>label.replaceAll("_"," ")).join(", ")}
                        </small>}
                      </span><b className="num">₹{item.price*item.quantity}</b>
                    </div>)}
                  </div>
                  <div className="between receipt-total">
                    <strong>Total</strong><strong className="num">₹{m.cart!.total}</strong>
                  </div>
                  {m.cart!.address && <small>Deliver to {m.cart!.address}{m.cart!.city?", "+m.cart!.city:""}</small>}
                  {showApprove && <div className="approval">
                    <button disabled={busy} className="primary" onClick={()=>send("yes")}><Check size={17}/>{pending==="confirm_again"?"Confirm again":"Yes, place order"}</button>
                    <button className="outline" disabled={busy} onClick={()=>send("no")}>No, keep cart</button>
                  </div>}
                </div> : <div>{m.text}</div>}
                <InferenceLabel usage={m.usage}/>
                {(m.kind==="placed" || m.kind==="tracking") && latest && <button className="link inline-order" onClick={()=>openTab("Orders")}><Clock3 size={14}/>Track order · {latest.status.toLowerCase().replaceAll("_"," ")} <Chevron/></button>}
                {!!m.tools?.length && <details><summary>{m.tools.length} tool {m.tools.length===1?"call":"calls"}</summary><div className="tool-trail">{m.tools.map((t,j)=><span key={j} className={"tool-chip"+(t.ok?"":" fail")}>{t.ok?"✓":"×"} {t.name} <em className="num">{t.ms}ms</em></span>)}</div></details>}
              </div>;
            })}
            {busy && <div className="thinking"><span className="dots" aria-hidden="true"><i/><i/><i/></span>{partial || steps.at(-1)?.name.replaceAll("_"," ") || "Thinking"}</div>}
            {!busy && followups.length>0 && <div className="followups">{followups.map(q=><button key={q} className="filter-chip" onClick={()=>send(q)}>{q}</button>)}</div>}
            <div ref={bottom}/>
          </div>}
          <div className="composer"><form onSubmit={e=>{e.preventDefault();send(input)}}>
            <input aria-label="Message Genie" placeholder="Ask Genie…" value={input} maxLength={800} onChange={e=>setInput(e.target.value)}/>
            <Voice setInput={setInput} read={read} setRead={setRead} busy={busy}/>
            <button className="primary icon" aria-label="Send message" disabled={busy||!input.trim()}><ArrowUp/></button>
          </form><small>Check dictated text before sending · Simulated orders only</small></div>
        </>}
      </section>
      {drawer && <button className="scrim" aria-label="Dismiss cart" onClick={()=>setDrawer(false)}/>}
      <aside className={drawer?"visible":""}>
        <button className="mobile icon close" aria-label="Close cart" onClick={()=>setDrawer(false)}><X/></button>
        {drawer && notice}
        {!ready ? <section className="panel safety-card">
          <div className="eyebrow"><ShieldCheck size={14}/> Server-enforced safety</div>
          <h2>Order with guardrails</h2>
          <ul>
            <li><Leaf size={16}/><span><b>Allergen & diet locked</b><small>Filtered server-side on every menu and cart edit.</small></span></li>
            <li><Wallet size={16}/><span><b>Hard budget cap</b><small>Your saved limit can never be exceeded by prompts.</small></span></li>
            <li><Check size={16}/><span><b>Explicit confirmation</b><small>Double confirmation required above ₹2,000.</small></span></li>
          </ul>
          <button className="primary wide" onClick={()=>modal("demo")}>Launch demo <ArrowUpRight size={16}/></button>
        </section> : <>
          <Basket cart={cart} storeName={cartStoreName} budget={profile.budget} busy={busy} change={change} clearAll={clearAll} ready={ready} pending={!!pending}
            open={()=>openTab("Explore")} review={()=>pending?openTab("Genie"):send("review cart")}/>
          <Group key={token} token={token} cart={cart} busy={busy} onUpdate={next=>{
            setCart(next);setPending("");setMessages(prev=>[...prev,{text:"Your cart changed. Review it again before confirming."}]);
          }}/>
          {latest && tab!=="Orders" && <Tracking order={latest} busy={busy} cancel={()=>cancel(latest)}/>}
          <button className="panel prefs" onClick={()=>modal("profile")}>
            <div className="between"><strong><Leaf size={17}/> Food preferences</strong><Settings2 size={16}/></div>
            <small>{diets[profile.diet]+" · ₹"+profile.budget+" · "+(profile.allergens.length?"Excludes "+profile.allergens.join(", "):"No exclusions saved")}</small>
          </button>
        </>}
      </aside>
    </main>
    <footer className="wrap foot"><small>Twiggy Genie · All orders and delivery states are simulated.</small></footer>
    {toast && <div className="toast" role="status" aria-live="polite">{toast}</div>}
    <dialog ref={dialog} aria-labelledby="dialog-title" onClose={()=>setError("")}>
      <button className="icon close" aria-label="Close" onClick={()=>dialog.current?.close()}><X/></button>
      <Account key={mode} mode={mode} setMode={setMode} profile={profile} busy={busy} submit={submit} hasItems={!!cart.items.length}
        logout={()=>void run(async()=>{try{await api("auth/logout",token,"POST")}finally{reset()}})}/>
      {notice}
    </dialog>
  </div>;
}

function Chevron(){return <ArrowUpRight size={14}/>}
