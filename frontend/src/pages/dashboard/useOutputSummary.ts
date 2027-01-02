import { useEffect, useState } from "react";
import { getOutputSummary, type OutputSummary } from "../../services/dashboardService";

/** Applications and scanned documents for today, this week and this month. */
export function useOutputSummary() {
  const [outputs, setOutputs] = useState<OutputSummary | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getOutputSummary()
      .then((data) => { if (!cancelled) setOutputs(data); })
      .catch(() => { if (!cancelled) setFailed(true); });
    return () => { cancelled = true; };
  }, []);

  return { outputs, failed };
}
