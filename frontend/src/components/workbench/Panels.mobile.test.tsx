import {afterEach,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen} from "@testing-library/react";
import {PoolPanel,ComparablesPanel,OpinionsPanel,RatiosPanel} from "./Panels";
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
function respond(data:unknown){vi.stubGlobal("fetch",vi.fn(async()=>({ok:true,json:async()=>data})));}
it("labels all ten comparable company fields without dropping source metadata",async()=>{
 respond({group:"Synthetic",selection_basis:"合成测试",rows:[{ticker:"SYNTH",price:100,market_cap:1e9,currency:"USD",ratio_source_url:"https://example.com/source"}],median_pe:null,median_pe_sample:0});
 render(<ComparablesPanel ticker="SYNTH"/>);const row=(await screen.findByText("SYNTH",{selector:"th"})).closest("tr")!;
 expect(Array.from(row.children).map(c=>c.getAttribute("data-label"))).toEqual(["股票","市价","市值（十亿）","P/E","Forward P/E","EV/EBITDA","P/S","ROE","ROA","报价时间 / 来源"]);
 expect(screen.getByRole("link",{name:/比率来源/})).toHaveAttribute("href","https://example.com/source");
});
it("keeps all pool controls visible as touchable named actions and labels each value",async()=>{
 vi.stubGlobal("fetch",vi.fn(async(input)=>({ok:true,json:async()=>String(input).includes("overview")?{running:false,rows:[{ticker:"SYNTH",price:100,base:120}]}:[]})));
 render(<PoolPanel pool={[{ticker:"SYNTH",currency:"USD"}]} onSelect={()=>{}}/>);
 const row=(await screen.findByRole("button",{name:"SYNTH"})).closest("tr")!;
 expect(row.querySelectorAll("td[data-label]")).toHaveLength(10);
 expect(screen.getByLabelText("最低上行空间")).toBeInTheDocument();
});
it("retains every market expectation value and labels period and source fields",async()=>{
 respond({estimates:{data_available:true,revenue:[{period:"FY30",avg:5,low:4,high:6,growth:.1,numberOfAnalysts:2}],earnings:[],source_url:"https://example.com/estimates",conditions:[{period:"FY30",period_end:"2030-12-31",gross_margin:.5,operating_income:2e9,free_cash_flow:1e9}]},articles:[]});
 render(<OpinionsPanel ticker="SYNTH"/>);
 const period=await screen.findByRole("table",{name:"市场预期假设"});
 expect(Array.from(period.querySelector("tbody tr")!.children).map(c=>c.getAttribute("data-label"))).toEqual(["财年","期末","毛利率","经营利润（十亿美元）","FCF（十亿美元）"]);
 expect(screen.getByRole("link",{name:/聚合预期来源/})).toHaveAttribute("href","https://example.com/estimates");
});

it("switches the phone ratio period without changing values or calculation bases",()=>{
 const result={values:{},metrics:{},valid:true,errors:[],unresolved:[],ratios:[{period:"FY25",metrics:{ROE:{value:.1,unit:"%",formula:"利润 / 平均权益"}}},{period:"FY26",metrics:{ROE:{value:.2,unit:"%",formula:"利润 / 平均权益"}}}]};
 const calculation={milliseconds:1,cases:{bear:result,base:result,bull:result}};
 render(<RatiosPanel calculation={calculation} scenario="base"/>);
 const first=screen.getByText("10.00%").closest("td")!;const second=screen.getByText("20.00%").closest("td")!;
 expect(first).not.toHaveAttribute("data-mobile-hidden");expect(second).toHaveAttribute("data-mobile-hidden","true");
 fireEvent.change(screen.getByRole("combobox",{name:"手机财务比率期间"}),{target:{value:"FY26"}});
 expect(first).toHaveAttribute("data-mobile-hidden","true");expect(second).not.toHaveAttribute("data-mobile-hidden");
 expect(screen.getByText("利润 / 平均权益")).toBeInTheDocument();expect(calculation.cases.base.ratios[0].metrics.ROE.value).toBe(.1);
});
