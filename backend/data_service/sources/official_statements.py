"""證交所／櫃買中心整批財報：每家公司最新一期的官方累計數字，供核對 FinMind 是否過期或有誤。"""
import json
import urllib.request
from datetime import date

from backend.data.universe import security
from backend.data_service.cache import ttl_cache

# 一般業最多，放最前面，多數公司查一份就找到；其餘為銀行、證券、金控、保險、異業
_KINDS = ("ci", "basi", "bd", "fh", "ins", "mim")
_INCOME_URLS = {"上市": "https://openapi.twse.com.tw/v1/opendata/t187ap06_L_{}",
                "上櫃": "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap06_O_{}"}
_QUARTER_END = {"1": "03-31", "2": "06-30", "3": "09-30", "4": "12-31"}


def _fetch(url: str) -> list[dict]:
    request = urllib.request.Request(url, headers={"User-Agent": "tw-stock-quant data-service"})
    with urllib.request.urlopen(request, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8-sig"))


def _amount(row: dict, matches) -> int | None:
    """千元 → 元；空白代表公司沒有申報這一項。"""
    text = next((value for name, value in row.items() if matches(name)), "")
    return round(float(text.replace(",", "")) * 1000) if text else None


@ttl_cache(seconds=21600)
def _income_table(url: str) -> dict[str, dict]:
    table = {}
    for row in _fetch(url):
        # 上櫃各表的欄名中英混用；沒有公司的表會給一列空白
        code = row.get("公司代號") or row.get("SecuritiesCompanyCode")
        year, season = row.get("年度") or row.get("Year"), row.get("季別") or row.get("Season")
        if not code or not year:
            continue
        as_of = row.get("出表日期") or row["Date"]
        table[code.strip()] = {
            "period": f"{int(year) + 1911}-{_QUARTER_END[season]}",
            "as_of": date(int(as_of[:-4]) + 1911, int(as_of[-4:-2]), int(as_of[-2:])).isoformat(),
            "basis": "year_to_date",
            "source_url": url,
            # 各業別科目名稱略有不同；銀行、證券、金控沒有「營業收入」
            "Revenue": _amount(row, lambda name: name == "營業收入"),
            "IncomeAfterTaxes": _amount(row, lambda name: name.startswith("本期") and "淨利" in name),
            "EquityAttributableToOwnersOfParent": _amount(
                row, lambda name: name.startswith("淨利") and "母公司業主" in name),
        }
    return table


def latest_income(ticker: str) -> dict | None:
    """官方最新一期累計損益（元）；官方整批沒有這家公司時回 None。"""
    template = _INCOME_URLS[security(ticker)["market"]]
    for kind in _KINDS:
        if found := _income_table(template.format(kind)).get(ticker):
            return found
    return None
