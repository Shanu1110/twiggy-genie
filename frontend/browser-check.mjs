import { chromium } from "playwright-core";
import { randomUUID } from "node:crypto";
import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";

await mkdir("/tmp/twiggy-shots", { recursive:true });
const browser = await chromium.launch({channel:"chrome",headless:true});
try {
  for (const width of [1440,390]) {
    const page=await browser.newPage({viewport:{width,height:width===390?844:960}});
    const errors=[];
    let trackingReads=0;
    page.on("request",r=>{if(r.method()==="GET" && /\/api\/orders\/[a-f0-9]+$/.test(r.url())) trackingReads++});
    page.on("pageerror",e=>errors.push(e.message));
    page.setDefaultTimeout(13000);
    const btn=(name)=>page.getByRole("button",{name,exact:true});
    const snap=async name=>{
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),"horizontal overflow");
      await page.screenshot({path:"/tmp/twiggy-shots/"+width+"-"+name+".png",fullPage:true});
    };
    const send=async text=>{
      await page.getByLabel("Message Genie").fill(text);
      await btn("Send message").click();
    };
    try {
      await page.goto("http://localhost:3000/",{waitUntil:"networkidle"});
      await page.evaluate(()=>document.fonts.ready);
      assert(await page.evaluate(()=>{
        const title=document.querySelector(".hero h1");
        const range=document.createRange();
        range.selectNodeContents(title);
        const plate=document.querySelector(".plate");
        const art=plate.parentElement.getBoundingClientRect();
        return range.getBoundingClientRect().right < art.left + art.width*0.15;
      }),"Hero heading must leave room for the illustration");
      await snap("home");
      if(width===1440) {
        const email=randomUUID()+"@example.org", password=randomUUID();
        await btn("Sign in").click();
        await btn("Sign up").click();
        await page.getByLabel("Email").fill(email);
        await page.getByLabel("Password").fill(password);
        await btn("Create account").click();
        await btn("Profile").click();
        await btn("Sign out").click();
        await btn("Sign in").click();
        await page.getByLabel("Email").fill(email);
        await page.getByLabel("Password").fill(password);
        await page.locator("dialog button.primary").click();
        await btn("Profile").click();
        await page.getByLabel("Budget").fill("8000");
        await page.getByLabel("peanut").check();
        await btn("Save changes").click();
        await page.locator("dialog").waitFor({state:"hidden"});
      } else {
        await btn("Try a demo order").click();
        await page.getByLabel("Budget").fill("8000");
        await btn("Start demo").click();
      }
      await btn("Profile").waitFor();
      await btn("Explore").click();
      await page.getByLabel("Search menus").fill("Chaat Hub 1");
      await page.locator(".store h3").filter({hasText:/^Chaat Hub 1$/}).click();
      await btn("Add Mysore Masala Dosa").first().click();
      await page.locator(".qty b").filter({hasText:/^1$/}).waitFor();
      await page.locator(".qty button").last().click();
      await page.getByText("₹686",{exact:true}).first().waitFor();
      await btn("Review order").click();
      await btn("Yes, place order").waitFor();
      await page.locator("details summary").filter({hasText:"tool calls"}).first().click();
      await page.getByText(/preview_order/).first().waitFor();
      await snap("preview");
      await btn("No, keep cart").click();
      await page.getByText(/No order placed/).waitFor();
      await send("make it ten");
      await btn("Yes, place order").click();
      await btn("Confirm again").click();
      await page.getByText(/Simulated order placed/).waitFor();
      await btn("Orders").click();
      if(width===1440) {
        await page.locator(".track h2").filter({hasText:/accepted/i}).waitFor({timeout:42000});
        console.log("PASS PLACED to ACCEPTED without refresh. Fallback requests",trackingReads);
        await snap("tracking");
      }
      await btn("Cancel order").click();
      await page.locator(".track h2").filter({hasText:/cancelled/i}).waitFor();
      await page.reload();
      await btn("Profile").waitFor();
      await btn("Orders").click();
      await page.getByText(/^cancelled$/i).first().waitFor();
      await btn("Toggle theme").click();
      await page.evaluate(()=>Promise.all(document.getAnimations().map(a=>a.finished)));
      await snap("history");
      assert.deepEqual(errors,[]);
      console.log(width,"PASS account, cart, chat, double consent, cancellation and refresh");
    } catch(e) {
      console.error("UI failure",width,errors,await page.locator("body").innerText().then(t=>t.slice(-700)));
      await page.screenshot({path:"/tmp/twiggy-shots/failure.png",fullPage:true});
      throw e;
    } finally {await page.close()}
  }
} finally {await browser.close()}
