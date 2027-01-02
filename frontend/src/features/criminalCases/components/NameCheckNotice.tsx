import { useEffect, useState } from "react";
import { checkNames } from "../../../services/recordService";
import { nameMatchMessage, type NameMatch } from "../nameCheck";

/** Warns about a possible duplicate client or conflict of interest. It never blocks saving. */
export function NameCheckNotice({
  newClient = "",
  clientIds = "",
  opposingParty = "",
}: {
  newClient?: string;
  /** Saved clients on this case, as comma-separated IDs. */
  clientIds?: string;
  opposingParty?: string;
}) {
  const names = JSON.stringify([newClient.trim(), clientIds, opposingParty.trim()]);
  const [result, setResult] = useState<{
    names: string;
    matches: NameMatch[] | null;
  }>({ names: "", matches: [] });

  useEffect(() => {
    const [client, ids, opponent] = JSON.parse(names) as string[];
    if (!client && !ids && !opponent) return;
    let current = true;
    const timer = window.setTimeout(() => {
      checkNames({
        new_client: client,
        client_ids: ids ? ids.split(",").map(Number) : [],
        opposing_party: opponent,
      })
        .then((matches) => current && setResult({ names, matches }))
        .catch(() => current && setResult({ names, matches: null }));
    }, 500);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [names]);

  const matches = result.names === names ? result.matches : [];
  return (
    <div role="status">
      {matches === null ? (
        <p className="text-sm text-[#4B5563]">
          The name check could not run, so a duplicate or conflict would not be
          shown here. You can still save.
        </p>
      ) : (
        matches.length > 0 && (
          <div className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm leading-6 text-amber-900">
            <p className="font-semibold">Check before saving</p>
            <ul className="mt-1 list-disc space-y-1 pl-5">
              {matches.map((match) => (
                <li key={`${match.kind}-${match.name}`} className="break-words">
                  {nameMatchMessage(match)}
                </li>
              ))}
            </ul>
            <p className="mt-1">
              Names can match by chance. You can still save.
            </p>
          </div>
        )
      )}
    </div>
  );
}
