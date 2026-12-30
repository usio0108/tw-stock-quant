import type { Metadata } from "next"
import { Panel } from "@/components/panel"
import { requireAdmin } from "@/lib/admin-auth"
import { AdminHeader } from "../admin-header"

export const metadata: Metadata = {
  title: "資料參考書｜台股分析",
  description: "資料從哪裡來、多久更新，以及整個網站通用的注意事項",
}

// 單一數字的說明寫在 lib/help.ts（滑過名稱顯示），這裡只放無法歸給某一個數字的內容。
const SOURCES = [
  { name: "Fugle（富果）", supplies: "指數、個股報價、五檔、分時、K 線、漲跌停價、52 週高低", updates: "盤中約 30 秒；日 K 收盤後", limit: "券商的資料，不是交易所。還原價沒有處理現金增資。規定不能轉給別人" },
  { name: "證交所、櫃買中心", supplies: "成交值、漲跌家數、法人、融資、排行榜、本益比、股本、每季財報、月營收、重大訊息、股票清單", updates: "每個交易日收盤後；財報與公告每天凌晨", limit: "重大訊息只提供最近一天，伺服器停機超過一天會缺中間的公告" },
  { name: "FinMind", supplies: "個股頁的法人、融資、財報、月營收、股利、新聞；現金流量表", updates: "開個股頁時抓，結果會暫存", limit: "免費版每小時有次數上限，超過時會暫時載入失敗。規定不能轉給別人" },
  { name: "公開資訊觀測站", supplies: "年報裡的長期負債與股本變動（F-score 用）、財報上傳日期", updates: "每年、每季", limit: "年報寫得不夠細時，F-score 會少幾項" },
  { name: "期交所", supplies: "台指期價格、外資未平倉", updates: "每個交易日收盤後", limit: "不含夜盤" },
  { name: "集保結算所", supplies: "千張大戶持股比例", updates: "每週", limit: "分母是集保庫存，不是全部股數" },
  { name: "國發會", supplies: "景氣燈號", updates: "每月，約晚一個月", limit: "之後可能回頭修正" },
  { name: "Yahoo（yfinance）", supplies: "國際指數、美元／台幣、美債 10 年、分析師目標價", updates: "指數盤中會延遲；其他每天", limit: "非官方的抓取工具，隨時可能中斷" },
  { name: "中央通訊社", supplies: "財經快訊", updates: "隨時", limit: "僅供個人非商業使用" },
]

const NOTES = [
  ["「—」代表沒有資料", "可能是來源沒有提供、暫時取不到，或這檔股票不適用。網站不會用 0 或假數字代替。"],
  ["示範資料只有一塊", "每週選股最下方收合的「評分與投組配置」是假資料，只為了先看版面，不能拿來做決定。其餘都是真實資料，或用真實資料計算。"],
  ["同一個數字可能有兩個版本", "個股頁的基本面研究來自 FinMind，選股名單用交易所的彙總表，兩者可能有極小差異。"],
  ["「資料待更新」只追蹤四家公司", "台積電、友達、環球晶、群創會比對官方新聞稿。其他股票沒有這項檢查，沒有提示不代表一定是最新。"],
  ["資料只留在你的瀏覽器", "自選股、最近看過與設定不會存到伺服器。換裝置或清除瀏覽器資料就會消失，自選股可以到設定頁備份。"],
]

export default async function DocsPage() {
  await requireAdmin()
  return (
    <>
      <AdminHeader current="/admin/docs" />
      <div className="mx-auto max-w-[80rem] space-y-3 px-4 py-4 md:px-6">
        <h1 className="flex h-9 items-center text-xl font-semibold text-white">資料參考書</h1>
        <p className="text-sm text-zinc-400">單一數字的說明在各頁：滑過或點一下有虛線的名稱就會出現。</p>
        <Panel title="資料從哪裡來">
          <ul className="px-4 pb-2 pt-1">
            {SOURCES.map((source) => (
              <li key={source.name} className="grid gap-x-6 gap-y-1 border-t border-white/6 py-3 text-sm leading-relaxed first:border-t-0 md:grid-cols-[9rem_minmax(0,1.4fr)_minmax(0,0.8fr)_minmax(0,1.2fr)]">
                <h3 className="font-medium text-zinc-100">{source.name}</h3>
                <p className="text-zinc-300">{source.supplies}</p>
                <p className="text-zinc-400">{source.updates}</p>
                <p className="text-zinc-400">{source.limit}</p>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel title="整個網站通用的注意事項">
          <dl className="grid gap-x-8 gap-y-4 px-4 pb-4 pt-2 text-sm leading-relaxed md:grid-cols-2">
            {NOTES.map(([title, text]) => <div key={title}><dt className="font-medium text-zinc-100">{title}</dt><dd className="mt-0.5 text-zinc-400">{text}</dd></div>)}
          </dl>
        </Panel>
      </div>
    </>
  )
}
