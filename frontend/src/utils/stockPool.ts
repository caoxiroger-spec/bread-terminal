/** 股票池：Markets / Screener / Watchlist 等页面共用的公司清单 */

export interface PoolStock {
  ticker: string;
  name: string;
  exchange: string;
  sector: string;
  industry: string;
}

export const STOCK_POOL: PoolStock[] = [
  { ticker: "NVDA", name: "NVIDIA Corporation", exchange: "NASDAQ", sector: "Technology", industry: "Semiconductors" },
  { ticker: "AMD", name: "Advanced Micro Devices", exchange: "NASDAQ", sector: "Technology", industry: "Semiconductors" },
  { ticker: "AVGO", name: "Broadcom Inc.", exchange: "NASDAQ", sector: "Technology", industry: "Semiconductors" },
  { ticker: "MU", name: "Micron Technology", exchange: "NASDAQ", sector: "Technology", industry: "Semiconductors" },
  { ticker: "TSM", name: "Taiwan Semiconductor", exchange: "NYSE", sector: "Technology", industry: "Semiconductors" },
  { ticker: "QCOM", name: "Qualcomm Inc.", exchange: "NASDAQ", sector: "Technology", industry: "Semiconductors" },
  { ticker: "INTC", name: "Intel Corporation", exchange: "NASDAQ", sector: "Technology", industry: "Semiconductors" },
  { ticker: "TXN", name: "Texas Instruments", exchange: "NASDAQ", sector: "Technology", industry: "Semiconductors" },
  { ticker: "AAPL", name: "Apple Inc.", exchange: "NASDAQ", sector: "Technology", industry: "Consumer Electronics" },
  { ticker: "MSFT", name: "Microsoft Corporation", exchange: "NASDAQ", sector: "Technology", industry: "Software" },
  { ticker: "GOOGL", name: "Alphabet Inc.", exchange: "NASDAQ", sector: "Communication", industry: "Internet Content" },
  { ticker: "AMZN", name: "Amazon.com Inc.", exchange: "NASDAQ", sector: "Consumer", industry: "E-Commerce" },
  { ticker: "META", name: "Meta Platforms", exchange: "NASDAQ", sector: "Communication", industry: "Internet Content" },
  { ticker: "TSLA", name: "Tesla Inc.", exchange: "NASDAQ", sector: "Consumer", industry: "Auto Manufacturers" },
  { ticker: "ARM", name: "Arm Holdings plc", exchange: "NASDAQ", sector: "Technology", industry: "Semiconductors" },
  { ticker: "GLW", name: "Corning Incorporated", exchange: "NYSE", sector: "Technology", industry: "Electronic Components" },
  { ticker: "MRVL", name: "Marvell Technology", exchange: "NASDAQ", sector: "Technology", industry: "Semiconductors" },
  { ticker: "BRK.B", name: "Berkshire Hathaway", exchange: "NYSE", sector: "Financial Services", industry: "Insurance" },
  { ticker: "PDD", name: "PDD Holdings", exchange: "NASDAQ", sector: "Consumer", industry: "Internet Retail" },
  { ticker: "NFLX", name: "Netflix Inc.", exchange: "NASDAQ", sector: "Communication", industry: "Entertainment" },
  { ticker: "ADBE", name: "Adobe Inc.", exchange: "NASDAQ", sector: "Technology", industry: "Software" },
  { ticker: "CRM", name: "Salesforce Inc.", exchange: "NYSE", sector: "Technology", industry: "Software" },
  { ticker: "ORCL", name: "Oracle Corporation", exchange: "NYSE", sector: "Technology", industry: "Software" },
  { ticker: "SAP", name: "SAP SE", exchange: "NYSE", sector: "Technology", industry: "Software" },
  { ticker: "SHOP", name: "Shopify Inc.", exchange: "NYSE", sector: "Technology", industry: "E-Commerce" },
];

export const DEFAULT_WATCHLIST = ["NVDA", "MSFT", "GOOG", "AAPL", "TSLA"];

export function stockByTicker(ticker: string): PoolStock | undefined {
  return STOCK_POOL.find((s) => s.ticker === ticker.toUpperCase());
}
