"""證交所／櫃買中心整批財報與月營收：每家公司最新一期的官方數字，供核對 FinMind 是否過期或有誤。"""
import json
import urllib.request
from datetime import date

from backend.data.universe import security
from backend.data_service.cache import ttl_cache

# 一般業最多，放最前面，多數公司查一份就找到；其餘為銀行、證券、金控、保險、異業
_KINDS = ("ci", "basi", "bd", "fh", "ins", "mim")
_URLS = {"上市": "https://openapi.twse.com.tw/v1/opendata/{}_L_{}",
         "上櫃": "https://www.tpex.org.tw/openapi/v1/mopsfin_{}_O_{}"}
# 各業別科目名稱略有不同；銀行、保險、金控沒有營業收入或流動項目，查不到就是 None
_STATEMENTS = {
    "income_statement": ("t187ap06", "year_to_date", {
        "Revenue": lambda name: name == "營業收入",
        "GrossProfit": lambda name: name == "營業毛利（毛損）淨額",
        "IncomeAfterTaxes": lambda name: name.startswith("本期") and "淨利" in name,
        "EquityAttributableToOwnersOfParent": lambda name: name.startswith("淨利") and "母公司業主" in name,
    }),
    "balance_sheet": ("t187ap07", "point_in_time", {
        "TotalAssets": lambda name: name in ("資產總計", "資產總額"),
        "Equity": lambda name: name in ("權益總計", "權益總額"),
        "CurrentAssets": lambda name: name == "流動資產",
        "CurrentLiabilities": lambda name: name == "流動負債",
    }),
}
REVENUE_URLS = {"上市": "https://openapi.twse.com.tw/v1/opendata/t187ap05_L",
                 "上櫃": "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O"}
_QUARTER_END = {"1": "03-31", "2": "06-30", "3": "09-30", "4": "12-31"}


def _fetch(url: str) -> list[dict]:
    request = urllib.request.Request(url, headers={"User-Agent": "tw-stock-quant data-service"})
    with urllib.request.urlopen(request, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8-sig"))


def _roc_date(text: str) -> str:
    return date(int(text[:-4]) + 1911, int(text[-4:-2]), int(text[-2:])).isoformat()


def _amount(row: dict, matches) -> int | None:
    """千元 → 元；空白代表公司沒有申報這一項。"""
    text = next((value for name, value in row.items() if matches(name)), "")
    return round(float(text.replace(",", "")) * 1000) if text else None


def statement_table(dataset: str, url: str) -> dict[str, dict]:
    _, basis, fields = _STATEMENTS[dataset]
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
            "as_of": _roc_date(as_of),
            "basis": basis,
            "source_url": url,
            "amounts": {field: _amount(row, matches) for field, matches in fields.items()},
        }
    return table


_table = ttl_cache(seconds=21600)(statement_table)


def statement_urls(dataset: str) -> list[str]:
    """兩個市場、六種業別格式的整批網址。"""
    return [template.format(_STATEMENTS[dataset][0], kind) for template in _URLS.values() for kind in _KINDS]


def latest(ticker: str, dataset: str) -> dict | None:
    """官方最新一期金額（元）；官方整批沒有這家公司時回 None。"""
    template = _URLS[security(ticker)["market"]]
    for kind in _KINDS:
        if found := _table(dataset, template.format(_STATEMENTS[dataset][0], kind)).get(ticker):
            return found
    return None


def revenue_rows(url: str) -> list[tuple[str, str, int, int | None]]:
    """（ticker, 月份 YYYY-MM, 當月營收, 去年當月營收），單位元；沒有當月營收的公司略過。"""
    rows = []
    for row in _fetch(url):
        revenue = _amount(row, lambda name: name == "營業收入-當月營收")
        if revenue is not None:
            rows.append((row["公司代號"].strip(), _roc_date(row["資料年月"] + "01")[:7], revenue,
                         _amount(row, lambda name: name == "營業收入-去年當月營收")))
    return rows


@ttl_cache(seconds=21600)
def _revenue_table(url: str) -> dict[str, dict]:
    table = {}
    for row in _fetch(url):
        month = _roc_date(row["資料年月"] + "01")
        year, number = int(month[:4]), int(month[5:7])
        previous = f"{year}-{number - 1:02d}-01" if number > 1 else f"{year - 1}-12-01"
        table[row["公司代號"].strip()] = {
            "period": month, "as_of": _roc_date(row["出表日期"]), "basis": "monthly", "source_url": url,
            # 去年同月是官方現行口徑：會計準則變動後可能已重編，和當年公布的數字不同
            "period_amounts": {day: {"revenue": _amount(row, lambda name, field=field: name == f"營業收入-{field}")}
                               for day, field in ((month, "當月營收"), (previous, "上月營收"),
                                                  (f"{year - 1}{month[4:]}", "去年當月營收"))},
        }
    return table


def latest_revenue(ticker: str) -> dict | None:
    """官方最新月份、上月與去年同月營收（元）；整批沒有這家公司時回 None。"""
    return _revenue_table(REVENUE_URLS[security(ticker)["market"]]).get(ticker)
