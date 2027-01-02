export interface NameMatch {
  kind: "duplicate_client" | "opposing_is_client" | "client_is_opposing";
  name: string;
  yours: boolean;
  handled_by: string[];
}

function handlers(match: NameMatch) {
  const people = [...(match.yours ? ["you"] : []), ...match.handled_by];
  return people.length > 1
    ? `${people.slice(0, -1).join(", ")} and ${people[people.length - 1]}`
    : (people[0] ?? "");
}

/** What was found and who to ask. Never details from a colleague's record. */
export function nameMatchMessage(match: NameMatch) {
  const handled = handlers(match);
  const by = handled ? `, handled by ${handled}` : "";
  const ask = match.handled_by.length
    ? `Ask ${match.handled_by.length > 1 ? "them" : match.handled_by[0]}`
    : match.yours
      ? "Check your record"
      : "Ask an administrator";
  if (match.kind === "duplicate_client") {
    return match.yours && !match.handled_by.length
      ? `You already have a client named "${match.name}". If this is the same person, use that record instead of adding a new one.`
      : `A client named "${match.name}" may already be on record${by}. ${ask} whether this is the same person.`;
  }
  return match.kind === "client_is_opposing"
    ? `"${match.name}" may be the opposing party in another case${by}. ${ask} about a conflict of interest.`
    : `"${match.name}" may be a client of this office${by}. ${ask} about a conflict of interest.`;
}
