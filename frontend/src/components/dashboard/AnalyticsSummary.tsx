import type { OutputSummary } from "../../services/dashboardService";
import { AnalyticsPanel, EmptyState } from "./AnalyticsPrimitives";

function dayLabel(value: string) {
  return new Date(`${value}T00:00:00`).toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
}

export default function AnalyticsSummary({
  sentences,
  periodLabel,
  outputs,
  outputsFailed,
}: {
  sentences: string[];
  periodLabel: string;
  outputs: OutputSummary | null;
  outputsFailed: boolean;
}) {
  return (
    <div className="mt-6 grid items-start gap-6 xl:grid-cols-2">
      <AnalyticsPanel title="Summary" subtitle={`What the records show · ${periodLabel}`} headerClassName="rounded-t-xl bg-[#604477]">
        <ul className="list-disc space-y-2 pl-5 text-sm leading-6 text-[#2B3642]">
          {sentences.map((sentence) => <li key={sentence} className="break-words">{sentence}</li>)}
        </ul>
      </AnalyticsPanel>

      <AnalyticsPanel title="Work completed" subtitle="Applications received and documents scanned, as of today. The date range does not change this table." headerClassName="rounded-t-xl bg-[#604477]">
        {!outputs ? (
          <EmptyState message={outputsFailed ? "These totals could not be loaded. Reload the page to try again." : "Loading totals…"} />
        ) : (
          <table className="w-full text-left text-sm text-[#2B3642]">
            <thead>
              <tr className="border-b border-[#CBD5E1] text-xs text-[#4B5563]">
                <th scope="col" className="py-2 pr-3 font-semibold">Period</th>
                <th scope="col" className="py-2 pr-3 text-right font-semibold">Applications</th>
                <th scope="col" className="py-2 text-right font-semibold">Documents scanned</th>
              </tr>
            </thead>
            <tbody>
              {([["Today", outputs.today], ["This week", outputs.week], ["This month", outputs.month]] as const).map(([label, row]) => (
                <tr key={label} className="border-b border-[#E5E7EB] font-semibold">
                  <th scope="row" className="py-2 pr-3">{label}</th>
                  <td className="py-2 pr-3 text-right tabular-nums">{row.applications}</td>
                  <td className="py-2 text-right tabular-nums">{row.documents}</td>
                </tr>
              ))}
              {[...outputs.daily].reverse().map((row) => (
                <tr key={row.date} className="border-b border-[#E5E7EB] text-[#4B5563] last:border-0">
                  <th scope="row" className="py-1.5 pr-3 font-normal">{dayLabel(row.date)}</th>
                  <td className="py-1.5 pr-3 text-right tabular-nums">{row.applications}</td>
                  <td className="py-1.5 text-right tabular-nums">{row.documents}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </AnalyticsPanel>
    </div>
  );
}
