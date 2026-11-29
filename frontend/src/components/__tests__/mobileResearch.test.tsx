import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import TabNav from "../dashboard/TabNav";
import WorkspaceGrid from "../WorkspaceGrid";
import AssumptionsTable from "../dashboard/AssumptionsTable";
import CompanyLayout from "@/app/company/[ticker]/layout";
const nav = vi.hoisted(()=>({push:vi.fn()}));
vi.mock("next/navigation",()=>({useParams:()=>({ticker:"SYNTH"}),usePathname:()=>"/company/SYNTH/dcf",useRouter:()=>nav}));
afterEach(()=>{cleanup(); localStorage.clear(); Object.defineProperty(window,"innerWidth",{value:1024,writable:true}); vi.clearAllMocks();});
describe("mobile company research interaction structure (not browser layout)",()=>{
 it.each([375,390,430])("does not drag or rewrite the desktop layout on a %ipx phone swipe",width=>{
  Object.defineProperty(window,"innerWidth",{value:width,writable:true});
  const layout={sample:{x:0,y:0,w:1,h:1}};
  render(<WorkspaceGrid storageKey="synthetic-mobile" defaultLayout={layout}><div id="sample" className="panel"><h2 data-drag>合成面板</h2><p>所有内容正常阅读</p></div></WorkspaceGrid>);
  const item=document.querySelector<HTMLElement>("[data-item-id=sample]")!;
  const before=item.getAttribute("style");
  fireEvent.pointerDown(screen.getByText("合成面板"),{pointerId:1,clientX:20,clientY:20});
  fireEvent.pointerMove(document.querySelector(".workspace-grid")!,{pointerId:1,clientX:100,clientY:100});
  fireEvent.pointerUp(document.querySelector(".workspace-grid")!,{pointerId:1});
  expect(item).toHaveAttribute("style",before);
  expect(document.querySelector(".workspace-grid")).toHaveAttribute("data-phone-layout","reading-stack");
  expect(localStorage.getItem("wg-layout:synthetic-mobile")).toBeNull();
  expect(document.body).not.toHaveClass("select-none");
 });
 it("edits one forecast year and preserves all other year values",()=>{
  const change=vi.fn(); const row={metric:"Synthetic growth",y2026e:"1",y2027e:"2",y2028e:"3",y2029e:"4",y2030e:"5"};
  render(<AssumptionsTable rows={[row]} onRowsChange={change}/>);
  const selected=screen.getByRole("combobox",{name:"手机DCF假设年份"});
  expect(screen.getByLabelText("Synthetic growth 2026E").closest("td")).not.toHaveAttribute("data-mobile-hidden");
  fireEvent.change(selected,{target:{value:"y2028e"}});
  const input=screen.getByLabelText("Synthetic growth 2028E");
  expect(input.closest("td")).not.toHaveAttribute("data-mobile-hidden");
  expect(screen.getByLabelText("Synthetic growth 2026E").closest("td")).toHaveAttribute("data-mobile-hidden","true");
  fireEvent.change(input,{target:{value:"7.25"}});fireEvent.blur(input);
  expect(change).toHaveBeenLastCalledWith([{...row,y2028e:"7.25"}]);
  expect(screen.getAllByRole("textbox")).toHaveLength(5);
 });
 it("keeps every company research route reachable through one phone selector",()=>{
  render(<CompanyLayout><p>当前页内容</p></CompanyLayout>);
  const control=screen.getByRole("combobox",{name:"手机公司研究功能"});
  expect(control).toHaveValue("dcf");expect(control.querySelectorAll("option")).toHaveLength(12);
  fireEvent.change(control,{target:{value:"financials"}});
  expect(nav.push).toHaveBeenCalledWith("/company/SYNTH/financials");
  expect(screen.getByText("当前页内容")).toBeInTheDocument();
 });
});

it("provides explicit pressed state and normal touch switching for both legacy views",()=>{
 const change=vi.fn();render(<TabNav active="Overview" onChange={change}/>);
 expect(screen.getByRole("button",{name:"Overview"})).toHaveAttribute("aria-pressed","true");
 fireEvent.click(screen.getByRole("button",{name:"DCF Model"}));expect(change).toHaveBeenCalledWith("DCF Model");
});
