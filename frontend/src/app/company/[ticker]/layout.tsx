"use client";
import { ReactNode } from "react";
import { useParams, usePathname, useRouter } from "next/navigation";
const VIEWS = [["", "公司概览"], ["financials", "财务报表"], ["dcf", "DCF 估值 / 编辑假设"], ["sensitivity", "敏感性分析"], ["scenario-matrix", "情景矩阵"], ["guidance", "管理层指引"], ["management-discussion", "管理层讨论"], ["cross-check", "交叉核验"], ["news", "股票新闻"], ["ai", "AI 研究"], ["x", "市场讨论"], ["export", "导出研究"]];
export default function CompanyLayout({children}: {children: ReactNode}) {
 const {ticker} = useParams<{ticker:string}>();
 const pathname = usePathname(); const router = useRouter();
 const base = `/company/${encodeURIComponent(ticker)}`;
 const selected = pathname.startsWith(base + "/") ? pathname.slice(base.length + 1).split("/")[0] : "";
 return <div className="phone-page company-phone"><nav className="phone-company-nav" aria-label="公司研究功能"><label>当前公司：{ticker}<select aria-label="手机公司研究功能" value={selected} onChange={event=>router.push(base + (event.target.value ? "/" + event.target.value : ""))}>{VIEWS.map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label></nav>{children}</div>;
}
