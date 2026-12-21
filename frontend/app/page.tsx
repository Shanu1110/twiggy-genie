import Workspace from "./workspace";
import { cities, type Store } from "./client";

export const dynamic = "force-dynamic";

export default async function Home({ searchParams }: {
  searchParams: Promise<{ city?: string; restaurant?: string }>
}) {
  const q = await searchParams;
  const city = cities.find(c => c === q.city) || cities[0];
  const api = process.env.API_ORIGIN || "http://127.0.0.1:8231";
  let stores: Store[] = [];
  try {
    const res = await fetch(api + "/api/restaurants?city=" + city,
      { cache: "no-store", signal: AbortSignal.timeout(8000) });
    if (res.ok) stores = await res.json();
    const selected = stores.find(s => s.id === q.restaurant);
    if (selected) {
      const menu = await fetch(api + "/api/restaurants/" + selected.id + "/menu",
        { cache: "no-store", signal: AbortSignal.timeout(8000) });
      if (menu.ok) selected.items = (await menu.json()).items;
    }
  } catch { /* The workspace offers a client-side retry. */ }
  return <Workspace initial={stores} city={city} restaurant={q.restaurant || ""} />;
}
