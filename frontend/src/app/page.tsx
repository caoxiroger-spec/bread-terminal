import { Suspense } from "react";
import Workbench from "@/components/workbench/Workbench";
export default function Home() { return <Suspense fallback={<p>读取模型工作台…</p>}><Workbench /></Suspense>; }
