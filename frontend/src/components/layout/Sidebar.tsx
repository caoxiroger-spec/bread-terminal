"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { LayoutDashboard, Star, BarChart3, Search, Bot, FileText, PieChart, Newspaper, Bell, FlaskConical, Database, Settings, PanelLeftClose, Wallet } from "lucide-react";
import { getDefaultTicker, setDefaultTicker } from "@/utils/ticker";

export default function Sidebar() {
  const pathname = usePathname();
  const search = useSearchParams();
  const [ticker, setTicker] = useState("NVDA");
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const update = () => setTicker(getDefaultTicker());
    const toggle = () => setOpen((value) => !value);
    update();
    window.addEventListener("bread:ticker", update);
    window.addEventListener("bread:menu", toggle);
    return () => { window.removeEventListener("bread:ticker", update); window.removeEventListener("bread:menu", toggle); };
  }, []);
  useEffect(() => { setOpen(false); }, [pathname, search.toString()]);
  const routeTicker = pathname.match(/^\/company\/([^/]+)/)?.[1];
  const currentTicker = routeTicker ? decodeURIComponent(routeTicker) : search.get("ticker") || ticker;
  const t = encodeURIComponent(currentTicker);
  const groups = [
    { title: "", items: [
      ["Dashboard", LayoutDashboard, "/"], ["Watchlist", Star, "/watchlist"],
      ["Portfolio", Wallet, "/portfolio"],
      ["Markets", BarChart3, "/markets"], ["Screener", Search, "/screener"],
      ["AI Research", Bot, `/company/${t}/ai`],
    ] },
    { title: "ANALYSIS", items: [
      ["财务与预测", FileText, `/?ticker=${t}&view=financials`], ["DCF Model", PieChart, `/?ticker=${t}&view=assumptions`],
      ["Comparables", BarChart3, `/?ticker=${t}&view=comparables`], ["Management Discussion", Newspaper, `/?ticker=${t}&view=management`],
    ] },
    { title: "TOOLS", items: [
      ["新闻与讨论", Newspaper, `/?ticker=${t}&view=news`],
      ["Alerts", Bell, `/?ticker=${t}&view=pool`],
      ["Scenario Lab", FlaskConical, `/?ticker=${t}&view=scenarios`],
    ] },
    { title: "SETTINGS", items: [["Data Sources", Database, "/settings"], ["Preferences", Settings, "/settings/preferences"]] },
  ];
  return <>
    {open && <button className="sidebar-scrim" aria-label="Close navigation" onClick={() => setOpen(false)} />}
    <aside className={`terminal-sidebar ${open ? "is-open" : ""}`} aria-label="Main navigation">
      <Link className="terminal-brand" href="/"><img src="/bread-icon.png" alt="" width={30} height={30} /><span>Bread-terminal</span></Link>
      <nav className="sidebar-navigation">{groups.map((group) => <div className="nav-group" key={group.title}>
        {group.title && <div className="nav-group-title">{group.title}</div>}
        {group.items.map(([label, Icon, href]) => {
          const hrefText = String(href);
          const desiredView = hrefText.includes("?") ? new URLSearchParams(hrefText.split("?")[1]).get("view") : null;
          const decodedPath = decodeURIComponent(pathname);
          const active = desiredView ? pathname === "/" && search.get("view") === desiredView : hrefText === "/" ? pathname === "/" && !search.get("view") : hrefText === "/portfolio" ? decodedPath === "/portfolio" || decodedPath.startsWith("/portfolio/") : decodedPath === decodeURIComponent(hrefText);
          const NavIcon = Icon as typeof Star;
          return <Link key={String(label)} href={String(href)} onClick={label === "Forecast" ? () => setDefaultTicker(currentTicker) : undefined} className={`nav-item ${active ? "active" : ""}`} aria-current={active ? "page" : undefined}><NavIcon size={15} /><span>{String(label)}</span></Link>;
        })}
      </div>)}</nav>
      <div className="sidebar-footer"><span className="status-dot" /><div>Local workspace<small>Bread-terminal 1.0</small></div><button className="icon-button mobile-only" title="Close navigation" onClick={() => setOpen(false)}><PanelLeftClose size={16} /></button></div>
    </aside>
  </>;
}
