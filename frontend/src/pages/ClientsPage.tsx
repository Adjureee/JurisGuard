import { useEffect, useState } from "react";
import toast from "react-hot-toast";
import { Link } from "react-router-dom";
import PageHeader from "../components/PageHeader";
import AddCaseModal from "../components/modals/AddCaseModal";
import ClientInformationModal from "../components/modals/ClientInformationModal";
import {
  EyeIcon,
  PlusIcon,
} from "../features/criminalCases/components/IntakeSelectionModals";
import MainLayout from "../layouts/MainLayout";
import {
  getClientRecord,
  listClientsPage,
  type ClientListItem,
} from "../services/recordService";
import type { CaseType, ClientRecord } from "../types";
import { useRememberedState } from "../utils/rememberedState";

const PAGE_SIZE = 50;
const pageButtonClass =
  "inline-flex h-9 items-center rounded-md border border-[#CBD5E1] bg-white px-3 text-sm font-medium text-[#334155] transition hover:bg-[#F8FAFC] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#704389] disabled:cursor-not-allowed disabled:opacity-50";
const rowButtonClass =
  "inline-flex items-center gap-1.5 whitespace-nowrap rounded-md border px-3 py-1.5 text-xs font-semibold transition duration-200";
const caseLinkClass =
  "inline-flex min-h-6 items-center font-semibold text-[#704389] underline underline-offset-2";

function ClientCases({ client }: { client: ClientListItem }) {
  if (!client.criminal_cases && !client.civil_cases) {
    return client.has_case ? (
      <>With another lawyer</>
    ) : (
      <span className="inline-block rounded-full bg-amber-100 px-2.5 py-1 text-xs font-bold text-amber-800">
        No case yet
      </span>
    );
  }
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1">
      {client.criminal_cases > 0 && (
        <Link to={`/cases?client=${client.client_id}`} className={caseLinkClass}>
          {client.criminal_cases} criminal
        </Link>
      )}
      {client.civil_cases > 0 && (
        <Link to={`/civil-cases?client=${client.client_id}`} className={caseLinkClass}>
          {client.civil_cases} civil
        </Link>
      )}
    </div>
  );
}

export default function ClientsPage() {
  const [search, setSearch] = useRememberedState("clients.search", "");
  const [withoutCase, setWithoutCase] = useRememberedState("clients.without-case", false);
  const [appliedSearch, setAppliedSearch] = useState(search.trim());
  const [page, setPage] = useState(1);
  const [reloadKey, setReloadKey] = useState(0);
  const [clients, setClients] = useState<ClientListItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [viewing, setViewing] = useState<ClientRecord | null>(null);
  const [newCase, setNewCase] = useState<{ client: ClientRecord; type: CaseType } | null>(null);
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const filtered = Boolean(appliedSearch) || withoutCase;

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setAppliedSearch(search.trim());
      setPage(1);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    let current = true;
    setLoading(true);
    setError("");
    listClientsPage({
      page,
      page_size: PAGE_SIZE,
      search: appliedSearch || undefined,
      without_case: withoutCase || undefined,
    })
      .then((result) => {
        if (!current) return;
        setClients(result.items);
        setTotal(result.total);
        setPage(Math.min(page, Math.max(1, Math.ceil(result.total / PAGE_SIZE))));
      })
      .catch((cause) => {
        if (!current) return;
        setClients([]);
        setTotal(0);
        setError(cause instanceof Error ? cause.message : "Unable to load clients");
      })
      .finally(() => current && setLoading(false));
    return () => {
      current = false;
    };
  }, [appliedSearch, page, reloadKey, withoutCase]);

  const openClient = async (clientId: string, show: (client: ClientRecord) => void) => {
    try {
      show(await getClientRecord(clientId));
    } catch {
      toast.error("Unable to open this client. Refresh the page and try again.");
    }
  };

  return (
    <MainLayout>
      <div className="records-workspace flex h-full max-w-full flex-col gap-4">
        <div className="shrink-0">
          <PageHeader
            eyebrow="Clients"
            title="Client Records"
            description="Find a client, see who has no case yet, and start a case."
            compact
          />
        </div>
        <div className="flex min-h-0 min-w-0 max-w-full flex-1 flex-col rounded-xl border border-[#CBD5E1] bg-white p-4 shadow-sm">
          <div className="mb-3 flex shrink-0 flex-wrap items-end gap-3">
            <label className="block min-w-0 flex-1 basis-64">
              <span className="text-[13px] font-semibold text-[#4B5563]">Search</span>
              <input
                type="text"
                placeholder="Client name or ID"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                className="mt-1 h-9 w-full rounded-md border border-[#D1D5DB] bg-white px-3 text-sm text-[#2B3642] outline-none transition placeholder:text-[#4B5563] focus:border-[#704389] focus:ring-2 focus:ring-[#704389]/20"
              />
            </label>
            <label className="flex h-9 items-center gap-2 text-sm font-medium text-[#4B5563]">
              <input
                type="checkbox"
                checked={withoutCase}
                onChange={(event) => {
                  setWithoutCase(event.target.checked);
                  setPage(1);
                }}
                className="h-4 w-4 accent-[#704389]"
              />
              Only clients without a case
            </label>
            <p role="status" className="basis-full text-sm text-[#526174]">
              {loading
                ? "Loading clients…"
                : error
                  ? "Client count unavailable"
                  : `${total.toLocaleString()} ${filtered ? "matching " : ""}${total === 1 ? "client" : "clients"}`}
            </p>
          </div>
          <div
            tabIndex={0}
            role="region"
            aria-label="Client records"
            className="records-table-scroll relative min-h-0 max-w-full flex-1 overflow-auto rounded-lg border border-[#CBD5E1]"
          >
            <table className="records-table records-cards w-full min-w-[860px] text-sm">
              <thead className="sticky top-0 z-10 border-b border-[#D1D5DB] bg-[#E5E7EB] text-xs text-[#374151]">
                <tr>
                  {["Client Name", "Client ID", "Contact No.", "Address", "Cases"].map((label) => (
                    <th key={label} className="px-3 py-3 text-left font-semibold">{label}</th>
                  ))}
                  <th className="px-3 py-3 text-right font-semibold"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E5E7EB]">
                {clients.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-5 py-10 text-center text-[#4B5563]">
                      {loading ? (
                        "Loading clients…"
                      ) : error ? (
                        <div role="alert">
                          <p className="font-semibold text-[#9F1239]">Unable to load clients.</p>
                          <p className="mt-1">{error}</p>
                          <button type="button" onClick={() => setReloadKey((key) => key + 1)} className="mt-3 rounded-lg bg-[#704389] px-4 py-2 text-sm font-semibold text-white hover:bg-[#5F3675]">Retry</button>
                        </div>
                      ) : filtered ? (
                        "No clients match this search."
                      ) : (
                        "No clients yet. Add one from Criminal Cases or Civil Cases."
                      )}
                    </td>
                  </tr>
                ) : (
                  clients.map((client) => (
                    <tr key={client.client_id} className="odd:bg-white even:bg-[#F9FAFB]">
                      <td data-label="Client Name" className="px-3 font-medium text-[#2B3642]">
                        <span>
                          {client.name}
                          {client.sex && <span className="whitespace-nowrap font-normal text-[#4B5563]"> · {client.sex}</span>}
                        </span>
                      </td>
                      <td data-label="Client ID" className="px-3 text-[#4B5563]">{client.client_id}</td>
                      <td data-label="Contact No." className="px-3 text-[#4B5563]">{client.contact_no || "-"}</td>
                      <td data-label="Address" className="px-3 text-[#4B5563]">{client.address || "-"}</td>
                      <td data-label="Cases" className="px-3 text-[#4B5563]"><div><ClientCases client={client} /></div></td>
                      <td className="px-3">
                        <div className="flex justify-end gap-2">
                          <button
                            type="button"
                            aria-label={`View ${client.name}`}
                            onClick={() => void openClient(client.client_id, setViewing)}
                            className={`${rowButtonClass} border-[#704389] bg-white text-[#704389] hover:bg-[#704389] hover:text-white`}
                          >
                            <EyeIcon />
                            View
                          </button>
                          {(["Criminal", "Civil"] as const).map((type) => (
                            <button
                              key={type}
                              type="button"
                              aria-label={`Add ${type.toLowerCase()} case for ${client.name}`}
                              title={`Add ${type.toLowerCase()} case`}
                              onClick={() => void openClient(client.client_id, (record) => setNewCase({ client: record, type }))}
                              className={`${rowButtonClass} border-[#D1D5DB] bg-white text-[#4B5563] hover:bg-[#F3F4F6]`}
                            >
                              <PlusIcon />
                              {type}
                            </button>
                          ))}
                        </div>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
          <div className="mt-3 flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-[#E2E8F0] pt-3">
            <p className="text-sm text-[#526174]">
              Page {page.toLocaleString()} of {pageCount.toLocaleString()} · {PAGE_SIZE} clients per page
            </p>
            <nav className="flex items-center gap-2" aria-label="Client record pages">
              <button type="button" onClick={() => setPage(page - 1)} disabled={page <= 1 || loading} className={pageButtonClass}>Previous</button>
              <button type="button" onClick={() => setPage(page + 1)} disabled={page >= pageCount || loading} className={pageButtonClass}>Next</button>
            </nav>
          </div>
        </div>
      </div>
      <ClientInformationModal client={viewing} onClose={() => setViewing(null)} />
      <AddCaseModal
        isOpen={newCase !== null}
        client={newCase?.client}
        caseType={newCase?.type}
        onClose={() => setNewCase(null)}
        onCaseSaved={() => setReloadKey((key) => key + 1)}
      />
    </MainLayout>
  );
}
