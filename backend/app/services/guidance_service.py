"""管理层指引(Management Guidance)数据服务。

数据诚实原则:
- 不伪造任何管理层指引数字。
- 提供真实、稳定的官方公开资源入口(IR 事件页 / 季度业绩页 / 演讲视频),
  以及通用的 YouTube 检索链接,方便用户直接收听电话会录音或查看访谈。
- 最新指引数字一律提示以公司官方新闻稿为准。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List

# 各公司官方 IR 关键入口(真实稳定的公开页面)。
_IR_RESOURCES: Dict[str, Dict[str, str]] = {
    "NVDA": {
        "website": "https://www.nvidia.com/en-us/",
        "events": "https://investor.nvidia.com/news-and-events/events/default.aspx",
        "results": "https://investor.nvidia.com/financial-info/quarterly-results/default.aspx",
        "presentations": "https://investor.nvidia.com/financial-info/investor-presentations/default.aspx",
        "video": "https://www.nvidia.com/en-us/on-demand/",
    },
    "AMD": {
        "website": "https://www.amd.com/en",
        "events": "https://ir.amd.com/news-and-events/events/default.aspx",
        "results": "https://ir.amd.com/financial-information/quarterly-results/default.aspx",
        "presentations": "https://ir.amd.com/financial-information/quarterly-results/default.aspx",
        "video": None,
    },
    "AVGO": {
        "website": "https://www.broadcom.com/",
        "events": "https://investors.broadcom.com/news-and-events/events/default.aspx",
        "results": "https://investors.broadcom.com/financial-information/quarterly-results/default.aspx",
        "presentations": None,
        "video": None,
    },
    "MU": {
        "website": "https://www.micron.com/",
        "events": "https://investors.micron.com/events-and-presentations",
        "results": "https://investors.micron.com/financials/quarterly-results/",
        "presentations": "https://investors.micron.com/events-and-presentations",
        "video": None,
    },
    "TSM": {
        "website": "https://www.tsmc.com/english",
        "events": "https://investor.tsmc.com/english/events",
        "results": "https://investor.tsmc.com/english/quarterly-results",
        "presentations": "https://investor.tsmc.com/english/quarterly-results",
        "video": None,
    },
    "QCOM": {
        "website": "https://www.qualcomm.com/",
        "events": "https://investor.qualcomm.com/events-and-presentations/default.aspx",
        "results": "https://investor.qualcomm.com/financial-information/quarterly-results/default.aspx",
        "presentations": None,
        "video": None,
    },
    "INTC": {
        "website": "https://www.intel.com/content/www/us/en/homepage.html",
        "events": "https://www.intc.com/news-events/events/default.aspx",
        "results": "https://www.intc.com/financials/quarterly-earnings",
        "presentations": None,
        "video": None,
    },
    "TXN": {
        "website": "https://www.ti.com/",
        "events": "https://investor.ti.com/events-and-presentations/default.aspx",
        "results": "https://investor.ti.com/financial-information/quarterly-results/default.aspx",
        "presentations": None,
        "video": None,
    },
    "AAPL": {
        "website": "https://www.apple.com/",
        "events": "https://investor.apple.com/investor-relations/events-and-presentations/default.aspx",
        "results": "https://investor.apple.com/investor-relations/earnings/default.aspx",
        "presentations": "https://investor.apple.com/investor-relations/events-and-presentations/default.aspx",
        "video": None,
    },
    "MSFT": {
        "website": "https://www.microsoft.com/en-us",
        "events": "https://www.microsoft.com/en-us/investor/events/default.aspx",
        "results": "https://www.microsoft.com/en-us/investor/",
        "presentations": None,
        "video": None,
    },
    "GOOGL": {
        "website": "https://abc.xyz/",
        "events": "https://abc.xyz/investor/events/",
        "results": "https://abc.xyz/investor/earnings/",
        "presentations": None,
        "video": None,
    },
    "AMZN": {
        "website": "https://www.aboutamazon.com/",
        "events": "https://ir.aboutamazon.com/events/default.aspx",
        "results": "https://ir.aboutamazon.com/financials/quarterly-results/default.aspx",
        "presentations": None,
        "video": None,
    },
    "META": {
        "website": "https://about.meta.com/",
        "events": "https://investor.atmeta.com/events-and-presentations/default.aspx",
        "results": "https://investor.atmeta.com/financials/?fa=quarterly",
        "presentations": None,
        "video": None,
    },
    "TSLA": {
        "website": "https://www.tesla.com/",
        "events": "https://ir.tesla.com/#/tab-events",
        "results": "https://ir.tesla.com/#/tab-quarterly-disclosure",
        "presentations": "https://ir.tesla.com/#/tab-quarterly-disclosure",
        "video": None,
    },
    "NFLX": {
        "website": "https://www.netflix.com/",
        "events": "https://ir.netflix.net/ir-overview/events-and-presentations/default.aspx",
        "results": "https://ir.netflix.net/ir-overview/financials/quarterly-earnings/default.aspx",
        "presentations": None,
        "video": None,
    },
    "ADBE": {
        "website": "https://www.adobe.com/",
        "events": "https://www.adobe.com/investor-relations/events/default.aspx",
        "results": "https://www.adobe.com/investor-relations/financial-documents/financial-reports.html",
        "presentations": None,
        "video": None,
    },
    "CRM": {
        "website": "https://www.salesforce.com/",
        "events": "https://investor.salesforce.com/events-and-presentations/default.aspx",
        "results": "https://investor.salesforce.com/financials/quarterly-results/default.aspx",
        "presentations": None,
        "video": None,
    },
    "ORCL": {
        "website": "https://www.oracle.com/",
        "events": "https://investor.oracle.com/events-and-presentations/default.aspx",
        "results": "https://investor.oracle.com/financials/quarterly-results/default.aspx",
        "presentations": None,
        "video": None,
    },
    "SAP": {
        "website": "https://www.sap.com/index.html",
        "events": "https://www.sap.com/investors/en/events.html",
        "results": "https://www.sap.com/investors/en/quarterly-results.html",
        "presentations": None,
        "video": None,
    },
    "SHOP": {
        "website": "https://www.shopify.com/",
        "events": "https://investors.shopify.com/events/default.aspx",
        "results": "https://investors.shopify.com/financials/default.aspx",
        "presentations": None,
        "video": None,
    },
}

# Share-class aliases apply only to official IR resources, not security identity or valuation.
_IR_RESOURCE_ALIASES = {"GOOG": "GOOGL"}

_YOUTUBE = "https://www.youtube.com/results?search_query="


def _search_url(q: str) -> str:
    return _YOUTUBE + q.replace(" ", "+")


def _build_items(ticker: str, company_name: str) -> List[Dict[str, Any]]:
    resource_ticker = ticker.upper()
    resource_ticker = _IR_RESOURCE_ALIASES.get(resource_ticker, resource_ticker)
    res = _IR_RESOURCES.get(resource_ticker)
    name_q = company_name or ticker

    items: List[Dict[str, Any]] = []
    if res:
        if res.get("events"):
            items.append(
                {
                    "title": "IR 事件日历 · 电话会直播与回放",
                    "url": res["events"],
                    "kind": "earnings_call",
                    "date": "",
                }
            )
        if res.get("results"):
            items.append(
                {
                    "title": "季度业绩中心 · 指引与新闻稿",
                    "url": res["results"],
                    "kind": "guidance",
                    "date": "",
                }
            )
        if res.get("presentations"):
            items.append(
                {
                    "title": "投资者演示材料",
                    "url": res["presentations"],
                    "kind": "earnings_call",
                    "date": "",
                }
            )
        if res.get("video"):
            items.append(
                {
                    "title": "官方视频点播(发布会/高管演讲)",
                    "url": res["video"],
                    "kind": "interview",
                    "date": "",
                }
            )

    # 实时检索入口(始终有效,跳转到最新公开内容)
    items.append(
        {
            "title": "搜索最新财报电话会录音 / 访谈",
            "url": _search_url(f"{name_q} {ticker} earnings call webcast"),
            "kind": "earnings_call",
            "date": "",
        }
    )
    items.append(
        {
            "title": "搜索管理层访谈 / 分析师会议",
            "url": _search_url(f"{name_q} CEO CFO interview earnings"),
            "kind": "interview",
            "date": "",
        }
    )
    return items


def get_guidance(ticker: str, company_name: str = "") -> Dict[str, Any]:
    ticker = ticker.upper()
    items = _build_items(ticker, company_name)

    guidance_items = [i for i in items if i["kind"] == "guidance"]
    call_items = [i for i in items if i["kind"] == "earnings_call"]
    interview_items = [i for i in items if i["kind"] == "interview"]

    return {
        "ticker": ticker,
        "company_name": company_name,
        "data_available": bool(items),
        "source": "curated_ir_links",
        "is_demo": False,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "note": "本页不展示伪造的指引数字。指引/电话会材料请以上方官方 IR 链接中的公司新闻稿为准。",
        "sections": [
            {
                "key": "management_guidance",
                "title": "管理层指引",
                "description": "收入 / 毛利 / EPS 指引及最新季报发布材料,点击直达公司官方季度业绩页。",
                "items": guidance_items,
            },
            {
                "key": "earnings_calls",
                "title": "电话会录音与回放",
                "description": "财报电话会议直播 / 回放、演示文稿及录音入口。",
                "items": call_items,
            },
            {
                "key": "interviews",
                "title": "管理层访谈与演讲",
                "description": "CEO / CFO 访谈、行业大会演讲、官方点播视频。",
                "items": interview_items,
            },
        ],
    }
