"use client";

import { useParams } from "next/navigation";
import StockNewsPage from "@/components/news/StockNewsPage";

export default function CompanyNewsPage() {
  const { ticker } = useParams<{ ticker: string }>();
  return <StockNewsPage ticker={ticker} />;
}
