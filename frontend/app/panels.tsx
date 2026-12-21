import {useState} from "react";
import {ArrowLeft,ArrowUpRight,Check,ChevronRight,Clock3,Leaf,Minus,Plus,Search,ShoppingBag,Star,Trash2,Utensils} from "lucide-react";
import {Cart,Store,Order} from "./client";

export function Basket({cart,budget,busy,change,review,open,ready,pending}:{
  cart:Cart; budget:number; busy:boolean; change:(id:string,n:number)=>void;
  review:()=>void;open:()=>void; ready:boolean;pending:boolean
}) {
  const count=cart.items.reduce((n,i)=>n+i.quantity,0);
  return <section className="panel basket">
    <div className="between"><h2><ShoppingBag size={21}/> Your cart</h2><span className="badge">{count}</span></div>
    {count===0?<div className="empty">
      <div className="bag"><ShoppingBag size={34} strokeWidth={1.5}/><Plus size={14}/></div>
      <strong>Your cart is empty</strong>
      <p>Ask Genie for ideas or pick a dish from a nearby kitchen.</p>
      <button className="link" onClick={open}>Browse menus <ArrowUpRight size={16}/></button>
    </div>:<>
      {cart.items.map(i=><div className="lineItem" key={i.dish_id}>
        <div className="between"><strong>{i.name}</strong><b>₹{i.price*i.quantity}</b></div>
        <small>{i.allergens.length?"Contains "+i.allergens.join(", "):"No allergens listed"}</small>
        <div className="between"><small>₹{i.price} each</small><div className="qty">
          <button aria-label={"Decrease "+i.name} disabled={busy} onClick={()=>change(i.dish_id,i.quantity-1)}>{i.quantity===1?<Trash2 size={15}/>:<Minus size={15}/>}</button>
          <b>{i.quantity}</b><button aria-label={"Increase "+i.name} onClick={()=>change(i.dish_id,i.quantity+1)} disabled={busy || i.quantity>=99}><Plus size={15}/></button>
        </div></div>
      </div>)}
      <div className="between total"><strong>Subtotal</strong><strong>₹{cart.total}</strong></div>
      <small><Clock3 size={15}/> Estimated arrival in {cart.eta_minutes} min</small>
    </>}
    {ready && <div className="meter">
      <div className="between"><small>Budget</small><small>₹{cart.total} / ₹{budget}</small></div>
      <progress max={budget} value={cart.total}/><small>₹{budget-cart.total} remaining</small>
    </div>}
    {count>0 && <button className="primary wide" onClick={review} disabled={busy}>{pending?"See confirmation":"Review order"} <ChevronRight size={17}/></button>}
  </section>;
}

const stages=["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"];
export function Tracking({order,cancel,busy}:{order:Order;cancel:()=>void;busy:boolean}) {
  const index=stages.indexOf(order.status);
  return <section className="panel track">
    <div className="eyebrow">Order #{order.order_id.slice(0,6)}</div>
    <h2>{order.status.replaceAll("_"," ").toLowerCase()}</h2>
    <p>{order.items.map(i=>i.quantity+" × "+i.name).join(", ")} · ₹{order.total}</p>
    {index>=0 && <ol>{stages.map((s,i)=><li key={s} className={i<index?"done":i===index?"current":""}>
      <span>{i<index && <Check size={12}/>}</span>{s.replaceAll("_"," ").toLowerCase()}</li>)}</ol>}
    {index>=0 && index<2 && <button className="link" disabled={busy} onClick={cancel}>Cancel order</button>}
  </section>;
}

export function Explorer({stores,selected,choose,add,ready,busy}:{
  stores:Store[];selected?:Store;choose:(id:string)=>void;add:(id:string)=>void;ready:boolean;busy:boolean
}) {
  const [filter,setFilter]=useState("");
  const matches=(v:string)=>v.toLowerCase().includes(filter.trim().toLowerCase());
  const shown=stores.filter(s=>matches(s.name+" "+s.cuisine));
  const dishes=selected?.items?.filter(d=>matches(d.name));
  return <div className="explorer">
    {selected && <button className="link" onClick={()=>choose("")}><ArrowLeft size={17}/> All restaurants</button>}
    <h1>{selected?.name || "Explore kitchens"}</h1>
    <p>{ready?"Filtered by your profile and budget.":"Open restaurants · Sign in or start a demo to filter by diet."}</p>
    <label className="search"><Search size={19}/><input aria-label="Search menus" type="search" value={filter} onChange={e=>setFilter(e.target.value)} placeholder={selected?"Find a dish":"Restaurant or cuisine"}/></label>
    <div className="grid">
      {selected ? dishes?.map(d=><article className="panel dish" key={d.id}>
        <div className="between"><small className={d.veg_type==="veg"?"veg":""}>{d.veg_type==="veg"?<Leaf size={14}/>:<Utensils size={14}/>}{d.jain_friendly?"Jain-friendly":d.veg_type}</small>
          <small>{d.eta_minutes || d.prep_minutes} min {d.eta_minutes?"ETA":"prep"}</small></div>
        <h3>{d.name}</h3>
        <small>Spice {d.spice_level}/5 · {d.allergens.length?"Contains "+d.allergens.join(", "):"No allergens listed"}</small>
        <div className="between"><b>₹{d.price}</b><button className="outline" aria-label={"Add "+d.name} disabled={busy} onClick={()=>add(d.id)}><Plus size={15}/> Add</button></div>
      </article>):shown.map((s,i)=><button key={s.id} className={"panel store tint"+i%4} disabled={busy} onClick={()=>choose(s.id)}>
        <div className="between"><span className="cuisine">{s.cuisine}</span><small><Star size={14} fill="currentColor"/>{s.rating.toFixed(1)}</small></div>
        <h3>{s.name}</h3><div className="between"><small>{s.items?s.items.length+" matches":"View menu"}</small><ArrowUpRight size={18}/></div>
      </button>)}
    </div>
    {(selected?!dishes?.length:!shown.length) && <p>No matches. Try another search or check your preferences.</p>}
  </div>;
}
