import type {
  BarangayStat,
  CaseCategoryStat,
  IntakeLoadAnalytics,
  MonthlyTrend,
  TerminatedDashboardStats,
} from "../../services/dashboardService";

function count(value: number, singular: string, plural = `${singular}s`) {
  return `${value} ${value === 1 ? singular : plural}`;
}

/** The single highest row. Nothing when rows tie, because naming one would mislead. */
function leader<T>(rows: T[], value: (row: T) => number): T | null {
  const [first, second] = [...rows].sort((a, b) => value(b) - value(a));
  return first && value(first) > 0 && (!second || value(first) > value(second)) ? first : null;
}

/** Put the charts into sentences. States only recorded counts, never causes or advice. */
export function describeAnalytics({
  monthlyTrends,
  intakeLoad,
  caseCategories,
  barangays,
  terminatedStats,
}: {
  monthlyTrends: MonthlyTrend[];
  intakeLoad: IntakeLoadAnalytics | null;
  caseCategories: CaseCategoryStat[];
  barangays: BarangayStat[];
  terminatedStats: TerminatedDashboardStats | null;
}): string[] {
  const sentences: string[] = [];
  const applications = monthlyTrends.reduce((sum, row) => sum + row.total_cases, 0);

  if (applications === 0) {
    sentences.push("No applications were recorded in this period.");
  } else {
    const busiest = leader(intakeLoad?.weekly ?? [], (row) => row.total_cases);
    sentences.push(
      `${count(applications, "application was", "applications were")} received.` +
        (busiest ? ` The busiest day was ${busiest.day}, with ${busiest.total_cases}.` : ""),
    );
  }

  const categoryTotal = caseCategories.reduce((sum, row) => sum + row.total_cases, 0);
  const topCategory = leader(caseCategories, (row) => row.total_cases);
  if (topCategory) {
    const share = Math.round((topCategory.total_cases / categoryTotal) * 100);
    sentences.push(`The most common case category was ${topCategory.category}: ${topCategory.total_cases} of ${categoryTotal} (${share}%).`);
  }

  const located = barangays.filter((row) => row.barangay !== "Address not provided");
  const mostClients = leader(located, (row) => row.total_cases);
  if (mostClients) {
    sentences.push(`The address with the most clients was ${mostClients.barangay}, with ${count(mostClients.total_cases, "client")}.`);
  }
  const mostActive = leader(located, (row) => row.active_cases);
  if (mostActive) {
    sentences.push(`The address with the most active cases was ${mostActive.barangay}, with ${count(mostActive.active_cases, "active case")}.`);
  }

  const closed = terminatedStats?.total ?? 0;
  if (closed > 0) {
    const reason = leader(terminatedStats?.by_reason ?? [], (row) => row.total_cases)?.reason;
    sentences.push(`${count(closed, "case was", "cases were")} closed.${reason ? ` The most common recorded reason was ${reason}.` : ""}`);
  } else {
    sentences.push("No cases were closed in this period.");
  }
  return sentences;
}
