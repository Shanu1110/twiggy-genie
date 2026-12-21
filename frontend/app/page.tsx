import Link from "next/link";

export const dynamic = "force-dynamic";
const cities = ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"];
type Store = { id: string; name: string; rating: number; cuisine: string };
type Dish = { id: string; name: string; price: number; veg_type: string; allergens: string[] };

async function api<T>(path: string): Promise<T> {
  const base = process.env.API_ORIGIN || "http://127.0.0.1:8231";
  const res = await fetch(base + path, { cache: "no-store", signal: AbortSignal.timeout(8000) });
  if (!res.ok) throw new Error("Catalogue unavailable");
  return res.json();
}

export default async function Home({ searchParams }: {
  searchParams: Promise<{ city?: string; restaurant?: string }>
}) {
  const q = await searchParams;
  const city = cities.find(c => c === q.city) || cities[0];
  let stores: Store[] = [], items: Dish[] = [], failed = false;
  try {
    stores = await api<Store[]>("/api/restaurants?city=" + city);
    const selected = stores.find(s => s.id === q.restaurant);
    if (selected) items = (await api<{ items: Dish[] }>("/api/restaurants/" + selected.id + "/menu")).items;
  } catch { failed = true; }
  const active = stores.find(s => s.id === q.restaurant);
  return <main>
    <header><b>twiggy<span> genie</span></b><small>Restaurant explorer</small></header>
    <h1>{active?.name || "What's cooking in " + city + "?"}</h1>
    <nav>{cities.map(c => <Link key={c} aria-current={c === city ? "page" : undefined}
      href={"/?city=" + c}>{c}</Link>)}</nav>
    {failed ? <p role="alert">The menu service is unavailable. Please try again shortly.</p> :
      active ? <>
        <Link href={"/?city=" + city}>← All open restaurants</Link>
        <p>Menu only · Check listed allergens before choosing a dish.</p>
        <section>{items.map(d => <article key={d.id}>
          <small>{d.veg_type}</small><h2>{d.name}</h2>
          <p>{d.allergens.length ? "Contains " + d.allergens.join(", ") : "No allergens listed"}</p>
          <strong>₹{d.price}</strong>
        </article>)}</section>
      </> : <>
        <p>{stores.length} restaurants open</p>
        <section>{stores.map(s => <Link className="card" key={s.id}
          href={`/?city=${city}&restaurant=${s.id}`}>
          <small>{s.cuisine}</small><h2>{s.name}</h2>
          <strong>★ {s.rating.toFixed(1)}</strong> · View menu →
        </Link>)}</section>
      </>}
  </main>;
}
