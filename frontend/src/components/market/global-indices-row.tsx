import { formatTimeShort } from "@/lib/utils"
import type { GlobalIndex } from "@/lib/types"

// 收盤顯示當地交易日（直接取字串，不轉時區）；盤中顯示使用者時區的報價時間
function sessionLabel({ quoted_at, is_open }: GlobalIndex) {
  if (!quoted_at) return "暫時取不到資料"
  return is_open ? `盤中 ${formatTimeShort(quoted_at)}` : `${quoted_at.slice(5, 10).replace("-", "/")} 收盤`
}

export function GlobalIndicesRow({ indices }: { indices: GlobalIndex[] }) {
  return (
    <div className="bg-zinc-900 border border-zinc-800 rounded-md p-4">
      <p className="text-xs text-muted-foreground mb-3">國際指數（判斷開盤情緒的參考）</p>
      <div className="flex flex-wrap gap-x-8 gap-y-2">
        {indices.map((idx) => (
          <div key={idx.name} className="flex items-baseline gap-2">
            <span className="text-sm text-zinc-400">{idx.name}</span>
            <span className="text-sm font-medium tabular-nums text-white">{idx.value?.toLocaleString() ?? "—"}</span>
            {idx.change_pct != null && (
              <span className={`text-xs tabular-nums ${idx.change_pct >= 0 ? "text-red-400" : "text-emerald-400"}`}>
                {idx.change_pct >= 0 ? "+" : ""}{idx.change_pct.toFixed(2)}%
              </span>
            )}
            <span className="text-xs text-muted-foreground tabular-nums">{sessionLabel(idx)}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
