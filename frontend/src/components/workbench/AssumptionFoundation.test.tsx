import { beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import Workbench from "./Workbench";
import { Cases, Cell, Workbook } from "./types";
const navigation = vi.hoisted(() => ({params: new URLSearchParams("ticker=NVDA&view=foundation"), push: vi.fn()}));
vi.mock("next/navigation", () => ({useSearchParams: () => navigation.params, useRouter: () => ({push: navigation.push})}));
vi.mock("@/components/news/StockNewsPage", () => ({default: () => <div>News</div>}));
vi.mock("./Panels", () => ({PoolPanel: () => null, RatiosPanel: () => null, ComparablesPanel: () => null, FilingsPanel: () => null, ManagementPanel: () => null, OpinionsPanel: () => null}));
const cell = (key: string, label: string, raw: number): Cell => ({key, label, raw, sheet:"假设",address:key.split("!")[1],row:1,column:2,formula:null,format:"0.00%",reason:"原模型依据",evidence:"",editable:true});
const rows=[cell("假设!B1","无风险利率 (Rf)",.0469),cell("假设!B2","股权风险溢价 (ERP)",.042)];
let doc: Workbook;
let payload: any;
beforeEach(() => {
 cleanup(); rows.splice(2); navigation.params=new URLSearchParams("ticker=NVDA&view=foundation");
 doc={ticker:"NVDA",revision:0,updated_at:null,cases:{bear:{},base:{},bull:{}},workbook_name:"test.xlsx",source_conflicts:[],source_fingerprint_current:"same",sheets:[{name:"摘要",rows:1,columns:2},{name:"假设",rows:2,columns:2}],cells:rows};
 payload={revision:0,rows,items:[{suggestion_id:"s1",status:"new",cell_key:"假设!B1",revision:0,targets:{base:{before:.0469,after:.0496,formula:"央行政策参照，10Y偏离27bp"}},evidence:{source_url:"https://fred.stlouisfed.org/series/DGS10"},updated_at:"2026-11-25T02:00:00Z"}],rates:{ust10y:{value:.0496,date:"2026-11-24",source:"FRED DGS10"},fed_funds:{lower:.0375,upper:.04}},events:{items:[]},retrieved_at:"2026-11-25T02:00:00Z",policy_rule:"央行政策为主要依据"};
 vi.stubGlobal("fetch",vi.fn(async (input,options) => {
 const url=String(input),body=options?.body ? JSON.parse(String(options.body)) : undefined;
 let data: unknown;
 if(url.includes("/foundation")) data=payload;
 else if(url.endsWith("/calculate")) data={milliseconds:1,cases:Object.fromEntries(["bear","base","bull"].map(name=>[name,{valid:true,errors:[],unresolved:[],ratios:[],values:Object.fromEntries(rows.map(c=>[c.key,(body.cases as Cases)[name as keyof Cases][c.key]?.value ?? c.raw])),metrics:{intrinsic:100}}]))};
 else if(url.endsWith("/dismiss")) data={items:[]};
 else if(url.includes("/quote?")) data={price:110,valuation_price:110,currency:"USD",data_available:true};
 else if(url.endsWith("/api/workbooks")) data=[{ticker:"NVDA",currency:"USD"}];
 else if(options?.method==="PUT") {doc={...doc,revision:1,cases:body.cases};data=doc;}
 else data=doc;
 return {ok:true,json:async()=>JSON.parse(JSON.stringify(data))} as Response;
 }));
});
const calls=()=>vi.mocked(fetch).mock.calls;
describe("assumption foundation workflows",()=>{
 it("shows actual fields and central bank references without automatic model writes",async()=>{
 render(<Workbench/>);await screen.findByText("央行政策为主要依据");
 expect(screen.getByRole("button",{name:"假设基础条件"})).toBeInTheDocument();
 expect(screen.getByText("联邦基金目标区间（政策参照）")).toBeInTheDocument();
 expect(screen.getByText("股权风险溢价 (ERP)")).toBeInTheDocument();
 expect(screen.getByRole("button",{name:"保存修订"})).toBeDisabled();
 expect(calls().some(([,options])=>options?.method==="PUT")).toBe(false);
 });
 it("accepts only to draft, carries suggestion id on explicit save",async()=>{
 render(<Workbench/>);fireEvent.click(await screen.findByRole("button",{name:"采纳到草稿"}));
 expect(screen.getByText("建议未保存")).toBeInTheDocument();
 expect(calls().some(([,options])=>options?.method==="PUT")).toBe(false);
 fireEvent.click(screen.getByRole("button",{name:"保存修订"}));
 await waitFor(()=>expect(doc.cases.base["假设!B1"]?.value).toBe(.0496));
 expect((doc.cases.base["假设!B1"] as any).suggestion_id).toBe("s1");
 expect(doc.cases.base["假设!B1"].reason).toContain("央行政策");
 });
 it("preserves manual overrides and does not overwrite them with auto suggestions",async()=>{
 render(<Workbench/>);const input=await screen.findByRole("textbox",{name:"基础 base 无风险利率 (Rf)"});
 fireEvent.change(input,{target:{value:"5.12"}});
 expect(screen.getByRole("button",{name:"采纳到草稿"})).toBeDisabled();
 expect(screen.getByText("人工修改未保存")).toBeInTheDocument();
 fireEvent.click(screen.getByRole("button",{name:"保存修订"}));
 await waitFor(()=>expect(doc.cases.base["假设!B1"]?.value).toBe(.0512));
 });
 it("ignores suggestion without saving workbook",async()=>{
 render(<Workbench/>);fireEvent.click(await screen.findByRole("button",{name:"忽略建议"}));
 await waitFor(()=>expect(screen.queryByRole("button",{name:"采纳到草稿"})).not.toBeInTheDocument());
 expect(calls().some(([url])=>String(url).endsWith("/suggestions/s1/dismiss"))).toBe(true);
 expect(screen.getByRole("button",{name:"保存修订"})).toBeDisabled();
 });
 it("refreshes macro data manually and handles missing CNY series explicitly",async()=>{
 payload.rates={china_10y:null,fed_funds:{}};payload.items=[];
 render(<Workbench/>);fireEvent.click(await screen.findByRole("button",{name:"刷新宏观数据"}));
 await waitFor(()=>expect(calls().some(([url])=>String(url).includes("/foundation?refresh=true"))).toBe(true));
 expect(screen.getAllByText("数据不可用").length).toBeGreaterThan(0);
 });

  it("shows only tax-relevant sources, keeps the draft value numeric, and explains missing revision time", async () => {
    const bundled = "管理层指引: Q2 FY27营收~$910亿；FY27一致预期$3913亿(+81%)。本模型FY+1取75%（低于共识，考虑产能制约）。毛利率指引75%±50bps，税率指引区间7-19%（长期17%）。";
    const tax: Cell & {basis?: Record<string, unknown>} = {
      key:"假设!B18", label:"有效税率", raw:.17, sheet:"假设", address:"B18", row:18, column:2, formula:null, format:"0.0%",
      reason:bundled, evidence:"FY21-25有效税率实际: 2025: 13.3%，5年均值 7.6%", editable:true,
      basis:{
        field_key:"tax_rate",
        relevant_reason:"税率指引区间7-19%（长期17%）",
        relevant_evidence:"FY21-25有效税率实际: 2025: 13.3%，5年均值 7.6%",
        attribution:"出处：管理层指引（原模型C列中与本字段直接相关的摘录）",
        gap:null,
        omitted_unrelated:true,
      }
    };
    rows.push(tax);
    payload.rows = [...rows];
    payload.revision_note = {updated_at:null, revision:0, available:false, display:"尚无已保存修订，因此没有修订时间（当前为原模型 r0）"};
    render(<Workbench/>);
    const input = await screen.findByRole("textbox", {name:"基础 base 有效税率"});
    expect(input).toHaveValue("17");
    expect((input as HTMLInputElement).value).not.toMatch(/管理层指引|营收|毛利率/);
    const reason = screen.getByRole("textbox", {name:"基础 B18 调整依据"});
    expect(reason).toHaveValue("");
    expect(screen.getByText(/税率指引区间7-19%/)).toBeInTheDocument();
    expect(screen.getByText(/FY21-25有效税率实际/)).toBeInTheDocument();
    expect(screen.queryByText(/Q2 FY27营收/)).not.toBeInTheDocument();
    expect(screen.queryByText(/毛利率指引75%/)).not.toBeInTheDocument();
    expect(screen.getAllByText("尚无已保存修订，因此没有修订时间（当前为原模型 r0）").length).toBeGreaterThan(0);
    expect(screen.queryByText("模型修订时间：时间不可用")).not.toBeInTheDocument();
  });
 it("shows public source provenance and adopts only after an explicit click", async () => {
   payload.rows = rows.map(c => c.key === "假设!B2" ? {...c, public_reference: {value:.0423, unit:"ratio", source:"NYU Stern / Damodaran", source_url:"https://pages.stern.nyu.edu/adamodar/erp", observed_at:"2025-12-31", published_at:"January 2026", period:"2025 annual FCFE", retrieved_at:"2026-11-25T03:00:00Z", last_checked_at:"2026-11-25T03:01:00Z", frequency:"年度", method:"Latest annual FCFE, not a daily quote", stale:false, can_adopt:true}} : c);
   render(<Workbench/>);
   expect(await screen.findByText("NYU Stern / Damodaran")).toBeInTheDocument();
   expect(screen.getByText(/观测日：2025-12-31/)).toBeInTheDocument();
   expect(screen.getByText(/更新频率：年度/)).toBeInTheDocument();
   expect(screen.getByRole("link",{name:"核对原始公开数据"})).toHaveAttribute("href","https://pages.stern.nyu.edu/adamodar/erp");
   expect(screen.getByRole("button",{name:"保存修订"})).toBeDisabled();
   fireEvent.click(screen.getByRole("button",{name:"采纳公开参照到草稿"}));
   expect(screen.getByText("人工修改未保存")).toBeInTheDocument();
   expect(calls().some(([,options])=>options?.method==="PUT")).toBe(false);
   fireEvent.click(screen.getByRole("button",{name:"保存修订"}));
   await waitFor(()=>expect(doc.cases.base["假设!B2"]?.value).toBe(.0423));
   expect(doc.cases.base["假设!B2"].reason).toContain("2025-12-31");
 });
 it("keeps stale public references visible with failure warning but cannot adopt them", async () => {
   payload.rows = rows.map(c=>({...c,public_reference:{value:.0423,unit:"ratio",source:"Last successful public data",observed_at:"2025-12-31",retrieved_at:"2026-11-24T03:00:00Z",last_checked_at:"2026-11-25T03:00:00Z",stale:true,error:"Source offline; previous success retained",can_adopt:false}}));
   render(<Workbench/>);
   await screen.findAllByText("Last successful public data");
   expect(screen.getAllByText("Source offline; previous success retained").length).toBe(2);
   expect(screen.getAllByText("过期 / 刷新失败，仅保留历史观测").length).toBe(2);
   expect(screen.queryByRole("button",{name:"采纳公开参照到草稿"})).not.toBeInTheDocument();
 });
});

it("keeps all four foundation data sections individually labelled for mobile cards", async () => {
 render(<Workbench/>);
 await screen.findByText("央行政策为主要依据");
 const table = screen.getByRole("region", {name:"假设基础条件"}).querySelector("table")!;
 const row = table.querySelector("tbody tr")!;
 expect(Array.from(row.querySelectorAll("td")).map(td => td.getAttribute("data-label"))).toEqual(["模型现行值", "市场参照 / 建议", "人工调整 / 草稿", "依据、来源与操作"]);
 expect(screen.getByRole("button", {name:"采纳到草稿"})).toBeInTheDocument();
 expect(screen.getByRole("button", {name:"保存修订"})).toBeDisabled();
});
