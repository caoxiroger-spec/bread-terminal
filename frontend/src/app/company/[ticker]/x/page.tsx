import { redirect } from "next/navigation";
import { companyPath } from "@/components/news/newsUtils";

export default function LegacyXPage({ params }: { params: { ticker: string } }) {
  redirect(companyPath(params.ticker));
}
