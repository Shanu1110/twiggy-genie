import "@fontsource-variable/dm-sans";
import "@fontsource-variable/fraunces";
import "./style.css";
import type { ReactNode } from "react";

export const metadata = { title: "Twiggy Genie · Food delivery simulator",
  description: "Ask Genie, explore local menus and track a simulated food order." };

export default function Layout({ children }: { children: ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
