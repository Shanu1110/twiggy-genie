import {useEffect,useRef,useState} from "react";
import {ArrowLeft,ArrowUpRight,Check,ChevronRight,Clock3,Flame,Leaf,Minus,Plus,Search,ShoppingBag,Star,Trash2} from "lucide-react";
import {Cart,Dish,Store,Order} from "./client";

function DietMark({veg,jain}:{veg:string;jain?:boolean}){
  const tone=veg==="veg"?"veg":veg==="egg"?"egg":"nonveg";
  const label=jain?"Jain vegetarian":veg==="veg"?"Vegetarian":veg==="egg"?"Egg":"Non-vegetarian";
  return <span className="diet-mark-wrap">
    <span className={"fssai "+tone} aria-label={label} title={label}><i/></span>
    <span>{jain?"Jain":veg==="veg"?"Veg":veg==="egg"?"Egg":"Non-veg"}</span>
  </span>;
}

function SpiceMeter({level}:{level:number}){
  return <span className="spice-meter" aria-label={"Spice "+level+" of 5"} title={"Spice "+level+"/5"}>
    {[1,2,3,4,5].map(n=><Flame key={n} size={12} className={n<=level?"lit":""} fill={n<=level?"currentColor":"none"}/>)}
  </span>;
}

export function Basket({cart,storeName,budget,busy,change,clearAll,review,open,ready,pending}:{
  cart:Cart; storeName?:string; budget:number; busy:boolean; change:(id:string,n:number)=>void;
  clearAll:()=>void; review:()=>void; open:()=>void; ready:boolean; pending:boolean
}) {
  const [confirmClear,setConfirmClear]=useState(false);
  const count=cart.items.reduce((n,i)=>n+i.quantity,0);
  const pct=budget>0?Math.min(100,Math.round((cart.total/budget)*100)):0;
  const meterTone=pct>=95?"danger":pct>=80?"warn":"";
  useEffect(()=>{if(count===0)setConfirmClear(false)},[count]);
  return <section className="panel basket">
    <div className="between">
      <div><h2><ShoppingBag size={20}/> Your cart</h2>{storeName && count>0 && <small className="cart-store">{storeName}</small>}</div>
      <div className="cart-head-actions">
        {count>0 && (confirmClear
          ? <button className="chip-danger" disabled={busy} onClick={()=>{setConfirmClear(false);clearAll()}}>Clear?</button>
          : <button className="icon-sm" aria-label="Clear cart" title="Clear cart" disabled={busy} onClick={()=>setConfirmClear(true)}><Trash2 size={15}/></button>)}
        <span className="badge num">{count}</span>
      </div>
    </div>
    {count===0?<div className="empty">
      <div className="bag"><ShoppingBag size={34} strokeWidth={1.5}/><Plus size={14}/></div>
      <strong>Your cart is empty</strong>
      <p>Ask Genie for ideas or pick a dish from a nearby kitchen.</p>
      <button className="link" onClick={open}>Browse menus <ArrowUpRight size={16}/></button>
    </div>:<>
      {cart.items.map(i=><div className="lineItem" key={i.dish_id}>
        <div className="between"><strong>{i.name}</strong><b className="num">₹{i.price*i.quantity}</b></div>
        {i.allergens.length>0
          ? <div className="pill-row">{i.allergens.map(a=><span className="allergen-pill" key={a}>{a.replace("_"," ")}</span>)}</div>
          : <small>No allergens listed</small>}
        <div className="between"><small className="num">₹{i.price} each</small><div className="qty">
          <button aria-label={"Decrease "+i.name} disabled={busy} onClick={()=>change(i.dish_id,i.quantity-1)}>{i.quantity===1?<Trash2 size={15}/>:<Minus size={15}/>}</button>
          <b className="num">{i.quantity}</b><button aria-label={"Increase "+i.name} onClick={()=>change(i.dish_id,i.quantity+1)} disabled={busy || i.quantity>=99}><Plus size={15}/></button>
        </div></div>
      </div>)}
      <div className="between total"><strong>Subtotal</strong><strong className="num">₹{cart.total}</strong></div>
      <small className="num"><Clock3 size={14}/> Estimated arrival in {cart.eta_minutes} min</small>
    </>}
    {ready && <div className={"meter "+meterTone}>
      <div className="between"><small>Budget</small><small className="num">₹{cart.total} / ₹{budget}</small></div>
      <progress max={budget} value={Math.min(cart.total,budget)}/>
      <small className="num">{budget-cart.total>=0?"₹"+(budget-cart.total)+" remaining":"Over budget by ₹"+(cart.total-budget)}</small>
    </div>}
    {count>0 && <button className="primary wide" onClick={review} disabled={busy}>{pending?"See confirmation":"Review order"} <ChevronRight size={17}/></button>}
  </section>;
}

const stages=["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"];
const stageLabels=["Placed","Accepted","Preparing","On the way","Delivered"];
export function Tracking({order,cancel,busy}:{order:Order;cancel:()=>void;busy:boolean}) {
  const index=stages.indexOf(order.status);
  const [secsLeft,setSecsLeft]=useState<number|null>(null);
  useEffect(()=>{
    if(!order.placed_at || index<0 || index>=2){setSecsLeft(null);return}
    const update=()=>setSecsLeft(Math.max(0,60-(Math.floor(Date.now()/1000)-order.placed_at!)));
    update();
    const id=window.setInterval(update,1000);
    return ()=>clearInterval(id);
  },[order.placed_at,index]);
  return <section className="panel track">
    <div className="between">
      <div className="eyebrow">Order #{order.order_id.slice(0,6)}</div>
      <span className={"status-pill "+(order.status==="CANCELLED"?"cancelled":order.status==="DELIVERED"?"done":"active")}>{order.status.replaceAll("_"," ").toLowerCase()}</span>
    </div>
    <h2>{order.status.replaceAll("_"," ").toLowerCase()}</h2>
    <p className="num">{order.items.map(i=>i.quantity+" × "+i.name).join(", ")} · ₹{order.total}</p>
    {index>=0 && <ol className="stepper" aria-label="Order progress">
      {stages.map((s,i)=><li key={s} className={i<index?"done":i===index?"current":""}>
        <span>{i<index?<Check size={11}/>:i+1}</span>
        <small>{stageLabels[i]}</small>
      </li>)}
    </ol>}
    {index>=0 && index<2 && <div className="track-cancel">
      <button className="link" disabled={busy} onClick={cancel}>Cancel order</button>
      {secsLeft!==null && <small className="num">{secsLeft}s left</small>}
    </div>}
  </section>;
}

type SortKey="rating"|"price"|"eta";
export function Explorer({stores,selected,choose,add,ready,busy}:{
  stores:Store[];selected?:Store;choose:(id:string)=>void;add:(id:string)=>void;ready:boolean;busy:boolean
}) {
  const [filter,setFilter]=useState("");
  const [chip,setChip]=useState("All");
  const [sort,setSort]=useState<SortKey>("rating");
  const searchRef=useRef<HTMLInputElement>(null);
  useEffect(()=>{
    const onKey=(e:KeyboardEvent)=>{
      if(e.key==="/" && document.activeElement?.tagName!=="INPUT" && document.activeElement?.tagName!=="TEXTAREA"){
        e.preventDefault();searchRef.current?.focus();
      }
    };
    window.addEventListener("keydown",onKey);
    return ()=>window.removeEventListener("keydown",onKey);
  },[]);
  const matches=(v:string)=>v.toLowerCase().includes(filter.trim().toLowerCase());
  const cuisines=Array.from(new Set(stores.map(s=>s.cuisine))).sort();
  const chips=selected ? ["All","Veg","Jain","Spicy 4+","Under ₹250"] : ["All",...cuisines];
  const shown=stores
    .filter(s=>(chip==="All"||s.cuisine===chip)&&matches(s.name+" "+s.cuisine))
    .sort((a,b)=>sort==="rating"?b.rating-a.rating:a.name.localeCompare(b.name));
  const dishes=(selected?.items||[])
    .filter((d:Dish)=>{
      if(!matches(d.name))return false;
      if(chip==="Veg")return d.veg_type==="veg";
      if(chip==="Jain")return d.jain_friendly;
      if(chip==="Spicy 4+")return d.spice_level>=4;
      if(chip==="Under ₹250")return d.price<=250;
      return true;
    })
    .sort((a,b)=>sort==="price"?a.price-b.price:sort==="eta"?(a.eta_minutes||a.prep_minutes)-(b.eta_minutes||b.prep_minutes):a.name.localeCompare(b.name));
  return <div className="explorer">
    {selected && <button className="link" onClick={()=>{setChip("All");setSort("rating");choose("")}}><ArrowLeft size={17}/> All restaurants</button>}
    <div className="between explore-head">
      <div>
        <h1>{selected?.name || "Explore kitchens"}</h1>
        <p>{ready?"Filtered by your profile and budget.":"Open restaurants · Sign in or start a demo to filter by diet."}</p>
      </div>
      <label className="sort-select" aria-label="Sort">
        <select value={sort} onChange={e=>setSort(e.target.value as SortKey)}>
          <option value="rating">{selected?"Name":"Top rated"}</option>
          {selected && <option value="price">Lowest price</option>}
          {selected && <option value="eta">Fastest ETA</option>}
          {!selected && <option value="price">Name A–Z</option>}
        </select>
      </label>
    </div>
    <label className="search"><Search size={19}/><input ref={searchRef} aria-label="Search menus" type="search" value={filter} onChange={e=>setFilter(e.target.value)} placeholder={selected?"Find a dish (press /)":"Restaurant or cuisine (press /)"}/></label>
    <div className="filter-chips" role="group" aria-label="Filter options">
      {chips.map(c=><button key={c} type="button" className={"filter-chip"+(chip===c?" active":"")} aria-pressed={chip===c} onClick={()=>setChip(c)}>{c}</button>)}
    </div>
    <div className="grid">
      {selected ? dishes.map(d=><article className="panel dish" key={d.id}>
        <div className="between">
          <DietMark veg={d.veg_type} jain={d.jain_friendly}/>
          <small className="num eta-pill"><Clock3 size={12}/> {d.eta_minutes || d.prep_minutes} min</small>
        </div>
        <h3>{d.name}</h3>
        <div className="dish-meta">
          <SpiceMeter level={d.spice_level}/>
          {d.allergens.length>0
            ? <div className="pill-row">{d.allergens.map(a=><span className="allergen-pill" key={a}>{a.replace("_"," ")}</span>)}</div>
            : <small className="safe-note">No listed allergens</small>}
        </div>
        <div className="between"><b className="price-lg num">₹{d.price}</b><button className="outline" aria-label={"Add "+d.name} disabled={busy} onClick={()=>add(d.id)}><Plus size={15}/> Add</button></div>
      </article>):shown.map((s,i)=><button key={s.id} className={"panel store tint"+i%4} disabled={busy} onClick={()=>{setChip("All");setSort("price");choose(s.id)}}>
        <div className="between"><span className="cuisine">{s.cuisine}</span><small className="rating-pill num"><Star size={13} fill="currentColor"/>{s.rating.toFixed(1)}</small></div>
        <h3>{s.name}</h3><div className="between"><small className="num">{s.items?s.items.length+" matches":"View menu"}</small><ArrowUpRight size={18}/></div>
      </button>)}
    </div>
    {(selected?!dishes.length:!shown.length) && <p className="empty-state">No matches for this filter. Try another search or clear filters.</p>}
  </div>;
}
