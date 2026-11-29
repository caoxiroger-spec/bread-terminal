"use client";

import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import {
  LayoutDashboard,
  Star,
  BarChart3,
  Search,
  Bot,
  FileText,
  PieChart,
  Scale,
  Newspaper,
  Bell,
  FlaskConical,
  Database,
  Settings,
  PanelLeftClose,
  Landmark,
  Wallet,
} from "lucide-react";
import { getDefaultTicker } from "@/utils/ticker";

type NavItem = [string, typeof Star, string];

export default function Sidebar() {
  const pathname = usePathname();
  const search = useSearchParams();
  const [ticker, setTicker] = useState("NVDA");
  const [open, setOpen] = useState(false);
  const drawer = useRef<HTMLElement>(null);

  useEffect(() => {
    if (!open || !window.matchMedia?.("(max-width: 900px)").matches) return;
    const previous = document.activeElement as HTMLElement | null;
    const oldOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const first = drawer.current?.querySelector<HTMLElement>("a, button");
    first?.focus();
    const keydown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        return;
      }
      if (event.key !== "Tab") return;
      const items = Array.from(drawer.current?.querySelectorAll<HTMLElement>("a, button") ?? []);
      const firstItem = items[0];
      const lastItem = items[items.length - 1];
      if (event.shiftKey && document.activeElement === firstItem) {
        event.preventDefault();
        lastItem?.focus();
      } else if (!event.shiftKey && document.activeElement === lastItem) {
        event.preventDefault();
        firstItem?.focus();
      }
    };
    document.addEventListener("keydown", keydown);
    return () => {
      document.body.style.overflow = oldOverflow;
      document.removeEventListener("keydown", keydown);
      previous?.focus();
    };
  }, [open]);

  useEffect(() => {
    const update = () => setTicker(getDefaultTicker());
    const toggle = () => setOpen((value) => !value);
    update();
    window.addEventListener("bread:ticker", update);
    window.addEventListener("bread:menu", toggle);
    return () => {
      window.removeEventListener("bread:ticker", update);
      window.removeEventListener("bread:menu", toggle);
    };
  }, []);

  useEffect(() => {
    setOpen(false);
  }, [pathname, search.toString()]);

  const routeTicker = pathname.match(/^\/company\/([^/]+)/)?.[1];
  const currentTicker = routeTicker
    ? decodeURIComponent(routeTicker)
    : search.get("ticker") || ticker;
  const t = encodeURIComponent(currentTicker);
  const groups: { title: string; items: NavItem[] }[] = [
    {
      title: "",
      items: [
        ["Dashboard", LayoutDashboard, "/"],
        ["Watchlist", Star, "/watchlist"],
        ["公司债券", Landmark, "/bonds"],
        ["我的持仓", Wallet, "/portfolio"],
        ["期权组合规划器", FlaskConical, "/portfolio/planner"],
        ["Markets", BarChart3, "/markets"],
        ["存储产业", Database, "/storage"],
        ["Screener", Search, "/screener"],
        ["AI Research", Bot, `/company/${t}/ai`],
      ],
    },
    {
      title: "ANALYSIS",
      items: [
        ["财务与预测", FileText, `/?ticker=${t}&view=financials`],
        ["DCF Model", PieChart, `/?ticker=${t}&view=assumptions`],
        ["假设基础条件", Scale, `/?ticker=${t}&view=foundation`],
        ["Comparables", BarChart3, `/?ticker=${t}&view=comparables`],
        ["Management Discussion", Newspaper, `/?ticker=${t}&view=management`],
      ],
    },
    {
      title: "TOOLS",
      items: [
        ["新闻与讨论", Newspaper, `/?ticker=${t}&view=news`],
        ["Alerts", Bell, `/?ticker=${t}&view=pool`],
        ["Scenario Lab", FlaskConical, `/?ticker=${t}&view=scenarios`],
      ],
    },
    {
      title: "SETTINGS",
      items: [
        ["Data Sources", Database, "/settings"],
        ["Preferences", Settings, "/settings/preferences"],
      ],
    },
  ];

  return (
    <>
      {open && (
        <button
          className="sidebar-scrim"
          aria-label="Close navigation"
          onClick={() => setOpen(false)}
        />
      )}
      <aside
        ref={drawer}
        id="bread-navigation"
        className={`terminal-sidebar ${open ? "is-open" : ""}`}
        aria-label="Main navigation"
      >
        <Link className="terminal-brand" href="/">
          <img src="/bread-icon.png" alt="" width={30} height={30} />
          <span>Bread-terminal</span>
        </Link>
        <nav className="sidebar-navigation">
          {groups.map((group) => (
            <div className="nav-group" key={group.title}>
              {group.title && <div className="nav-group-title">{group.title}</div>}
              {group.items.map(([label, Icon, href]) => {
                const query = String(href).includes("?")
                  ? new URLSearchParams(String(href).split("?")[1])
                  : null;
                const desiredView = query?.get("view") ?? null;
                const active = desiredView
                  ? pathname === "/" && search.get("view") === desiredView
                  : href === "/"
                    ? pathname === "/" && !search.get("view")
                    : decodeURIComponent(pathname) === decodeURIComponent(String(href));
                const NavIcon = Icon;
                return (
                  <Link
                    key={String(label)}
                    href={String(href)}
                    className={`nav-item ${active ? "active" : ""}`}
                    aria-current={active ? "page" : undefined}
                  >
                    <NavIcon size={15} />
                    <span>{String(label)}</span>
                  </Link>
                );
              })}
            </div>
          ))}
        </nav>
        <div className="sidebar-footer">
          <span className="status-dot" />
          <div>
            Local workspace
            <small>Bread-terminal 1.0</small>
          </div>
          <button
            className="icon-button mobile-only"
            title="Close navigation"
            aria-label="关闭导航"
            onClick={() => setOpen(false)}
          >
            <PanelLeftClose size={16} />
          </button>
        </div>
      </aside>
      <nav className="mobile-tabbar" aria-label="手机快捷导航">
        <Link href="/portfolio" aria-current={pathname === "/portfolio" ? "page" : undefined}>
          <Wallet size={20} />
          <span>持仓</span>
        </Link>
        <Link
          href="/portfolio/planner"
          aria-current={pathname === "/portfolio/planner" ? "page" : undefined}
        >
          <FlaskConical size={20} />
          <span>规划器</span>
        </Link>
        <Link href="/" aria-current={pathname === "/" ? "page" : undefined}>
          <LayoutDashboard size={20} />
          <span>研究</span>
        </Link>
        <button
          type="button"
          aria-expanded={open}
          aria-controls="bread-navigation"
          onClick={() => setOpen(!open)}
        >
          <PanelLeftClose size={20} />
          <span>{open ? "收起" : "全部功能"}</span>
        </button>
      </nav>
    </>
  );
}
