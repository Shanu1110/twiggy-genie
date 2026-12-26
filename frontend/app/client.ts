export const cities = ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"];
export const diets = {veg:"Vegetarian", nonveg:"Non-vegetarian", jain:"Jain", eggetarian:"Eggetarian"};
export const allergens = ["peanut","tree_nut","gluten","dairy","egg","soy","shellfish"];
export type Profile = {city:string; diet:keyof typeof diets; allergens:string[]; budget:number;
  address:string; lat?:number|null; lng?:number|null};
export type Dish = {id:string; name:string; price:number; veg_type:string; spice_level:number;
  allergens:string[]; eta_minutes?:number; prep_minutes:number; jain_friendly:boolean};
export type Store = {id:string; name:string; cuisine:string; rating:number; items?:Dish[]};
export type Cart = {restaurant_id:string|null; total:number; eta_minutes:number; address?:string; city?:string;
  items:{dish_id:string; name:string; quantity:number; price:number; allergens:string[]}[]};
export type Order = Cart & {order_id:string; status:string; placed_at?:number};
export type Step = {name:string; ok?:boolean; ms?:number};
export type Reply = {kind:string; reply:string; tools:Step[]; cart?:Cart; order?:Order;
  usage?:{mode:string; model?:string; backup?:boolean; fallback_reason?:string}};
export const empty:Cart = {restaurant_id:null, items:[], total:0, eta_minutes:0};
export const initialProfile = (city:string):Profile =>
  ({city, diet:"veg", allergens:[], budget:500, address:"City centre"});

export async function request(path:string, token:string, method="GET", body?:unknown, signal?:AbortSignal) {
  const response = await fetch("/api/"+path,{method, cache:"no-store", signal,
    headers:{"Content-Type":"application/json", ...(token ? {Authorization:"Bearer "+token} : {})},
    body:body === undefined ? undefined : JSON.stringify(body)});
  if (!response.ok) {
    const info = await response.json().catch(()=>({}));
    if (response.status===401 && token) window.dispatchEvent(new Event("session-expired"));
    const reason = Array.isArray(info.detail) ? info.detail[0]?.msg : info.detail;
    throw new Error(reason || "Service unavailable. Please retry.");
  }
  return response;
}
export async function api<T>(...args:Parameters<typeof request>):Promise<T> {
  return (await request(...args)).json();
}
export async function events(response:Response, onEvent:(name:string,value:any)=>void) {
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
  let buffer="";
  try {
    for (;;) {
      const {done,value} = await reader.read();
      if (done) break;
      buffer = (buffer+value).replace(/\r\n/g,"\n");
      let end;
      while ((end=buffer.indexOf("\n\n"))>=0) {
        const lines=buffer.slice(0,end).split("\n");
        buffer=buffer.slice(end+2);
        const data=lines.find(line=>line.startsWith("data:"));
        if (data) onEvent(lines.find(line=>line.startsWith("event:"))?.slice(6).trim() || "message",
          JSON.parse(data.slice(5)));
      }
    }
  } finally { await reader.cancel(); }
}
