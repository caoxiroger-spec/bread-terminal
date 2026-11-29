import type {AnchorHTMLAttributes} from "react";
import {afterEach,beforeEach,expect,it,vi} from "vitest";
import {cleanup,fireEvent,render,screen,waitFor} from "@testing-library/react";
import AIPage from "../company/[ticker]/ai/page";
import SensitivityPage from "../company/[ticker]/sensitivity/page";
import ScenarioPage from "../company/[ticker]/scenario-matrix/page";
import CrossCheckPage from "../company/[ticker]/cross-check/page";
import GuidancePage from "../company/[ticker]/guidance/page";
import {modelDefaults} from "./regression-helpers";
const api=vi.hoisted(()=>({get:vi.fn(),post:vi.fn()}));
vi.mock("@/services/api",()=>({api,default:api,apiUrl:(path:string)=>"/api"+path}));
vi.mock("next/navigation",()=>({useParams:()=>({ticker:"SYNTH"})}));
vi.mock("next/link",()=>({default:(props:AnchorHTMLAttributes<HTMLAnchorElement>)=><a {...props}/>}));
beforeEach(()=>{vi.resetAllMocks();api.get.mockResolvedValue(modelDefaults());});
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
it("uses a labelled multiline research question and does not submit from the phone Return key",async()=>{
 const fetchMock=vi.fn(async()=>({ok:true,json:async()=>({configured:false,provider:"synthetic"})}));vi.stubGlobal("fetch",fetchMock);
 render(<AIPage/>);await screen.findByText("synthetic");
 const question=screen.getByRole("textbox",{name:"研究问题"});expect(question.tagName).toBe("TEXTAREA");
 fireEvent.change(question,{target:{value:"第一行\n第二行"}});fireEvent.keyDown(question,{key:"Enter"});
 expect(question).toHaveValue("第一行\n第二行");expect(fetchMock).toHaveBeenCalledTimes(1);
 expect(screen.getByRole("button",{name:"提问"})).toBeInTheDocument();
});
it("changes sensitivity dimensions using the phone selector and keeps the matrix in its own named scroll region",async()=>{
 api.post.mockResolvedValue({x_values:[.1,.2],y_values:[.01,.02],grid:[[100,110],[120,130]],base_intrinsic:100});
 render(<SensitivityPage/>);await screen.findByRole("region",{name:"敏感性矩阵"});
 fireEvent.change(screen.getByRole("combobox",{name:"手机敏感性维度"}),{target:{value:"growth_margin"}});
 await waitFor(()=>expect(api.post).toHaveBeenLastCalledWith("/dcf/sensitivity",expect.objectContaining({x_axis:"revenue_growth",y_axis:"ebit_margin"})));
 expect(screen.getByRole("region",{name:"敏感性矩阵"})).toHaveAttribute("tabindex","0");
});
it("keeps all scenario value/probability inputs and submits the edited probability without changing the model context",async()=>{
 api.post.mockResolvedValue({dimensions:{revenue_growth:[.1,.2],ebit_margin:[.2,.3],wacc:[.1]},combinations:[{wacc:.1,ebit_margin:.2,revenue_growth:.1,intrinsic_per_share:100}],stats:{},total_combinations:1});
 render(<ScenarioPage/>);await screen.findByRole("region",{name:"情景估值矩阵"});
 expect(document.querySelectorAll(".phone-scenario-entry")).toHaveLength(9);
 expect(screen.getAllByRole("spinbutton")).toHaveLength(18);
 fireEvent.change(screen.getByLabelText("Revenue Growth low probability"),{target:{value:"0.6"}});
 fireEvent.click(screen.getByRole("button",{name:"Recalculate matrix"}));
 await waitFor(()=>expect(api.post).toHaveBeenLastCalledWith("/dcf/scenario-matrix",expect.objectContaining({growth_probabilities:[.6,.5,.2],ticker:"SYNTH"})));
});
it("retains all five labelled cross-check result fields in a phone record",async()=>{
 api.post.mockResolvedValue({current_price:100,methods:[{method:"dcf",label:"合成DCF",data_available:true,implied_price:120,upside:20,note:"合成"}]});
 render(<CrossCheckPage/>);const row=(await screen.findByText("合成DCF",{selector:"td"})).closest("tr")!;
 expect(Array.from(row.children).map(c=>c.getAttribute("data-label"))).toEqual(["方法","隐含价","Upside","数据可用","备注"]);
 expect(document.querySelector(".phone-crossbar")).toHaveTextContent("合成DCF");
});
it("does not hide the guidance material kind on the phone",async()=>{
 api.get.mockResolvedValue({ticker:"SYNTH",data_available:true,sections:[{key:"test",title:"合成公开材料",items:[{title:"Synthetic interview",kind:"interview",url:"https://example.com/interview",date:"2026-01-01"}]}]});
 render(<GuidancePage/>);const kind=await screen.findByText("访谈",{selector:"span"});
 expect(kind).toHaveClass("phone-guidance-kind");expect(kind).not.toHaveClass("hidden");
});
