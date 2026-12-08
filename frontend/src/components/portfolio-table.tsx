"use client";

import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  Columns3,
  CopyMinus,
  Database,
  Download,
  ExternalLink,
  ListFilter,
  Pencil,
  Search,
  Star,
  Trash2,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import useSWR from "swr";

import { EmptyState, ErrorState, ScoreBadge, TableSkeleton } from "@/components/common";
import { PortfolioDetailSheet } from "@/components/portfolio-detail";
import { TagInput } from "@/components/tag-input";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import {
  api,
  downloadExport,
  errorMessage,
  fetcher,
  toQuery,
  type ExportFormat,
  type Facets,
  type Portfolio,
  type PortfolioFilters,
  type PortfolioPage,
} from "@/lib/api";
import { formatDate, hostOf } from "@/lib/format";
import { cn } from "@/lib/utils";

type ColumnKey = "title" | "location" | "skills" | "score" | "email" | "phone" | "links" | "years" | "status" | "scraped" | "url";

const COLUMNS: { key: ColumnKey; label: string; sort?: string; defaultVisible: boolean }[] = [
  { key: "title", label: "Title", sort: "professional_title", defaultVisible: true },
  { key: "location", label: "Location", sort: "country", defaultVisible: true },
  { key: "skills", label: "Skills", defaultVisible: true },
  { key: "score", label: "Score", sort: "match_score", defaultVisible: true },
  { key: "email", label: "Email", sort: "business_email", defaultVisible: true },
  { key: "phone", label: "Phone", sort: "business_phone", defaultVisible: true },
  { key: "links", label: "Links", defaultVisible: true },
  { key: "years", label: "Experience", sort: "years_experience", defaultVisible: false },
  { key: "status", label: "Website", sort: "website_status", defaultVisible: false },
  { key: "url", label: "URL", sort: "portfolio_url", defaultVisible: false },
  { key: "scraped", label: "Scraped", sort: "scraped_at", defaultVisible: true },
];
const PAGE_SIZES = [10, 25, 50, 100];
const VALIDITY_ITEMS = [
  { value: "valid", label: "Valid portfolios" },
  { value: "rejected", label: "Rejected sites" },
  { value: "all", label: "All scraped sites" },
];
const STORAGE_KEY = "portfolio-table-columns-v2";

function useDebounced<T>(value: T, delay = 300): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delay);
    return () => window.clearTimeout(timer);
  }, [value, delay]);
  return debounced;
}

function SortHeader({
  label,
  column,
  sort,
  order,
  onSort,
  className,
}: {
  label: string;
  column?: string;
  sort: string;
  order: "asc" | "desc";
  onSort: (column: string) => void;
  className?: string;
}) {
  if (!column) return <TableHead className={className}>{label}</TableHead>;
  const active = sort === column;
  const Icon = !active ? ArrowUpDown : order === "asc" ? ArrowUp : ArrowDown;
  return (
    <TableHead className={className} aria-sort={active ? (order === "asc" ? "ascending" : "descending") : "none"}>
      <button type="button" onClick={() => onSort(column)} className="-ml-1 inline-flex items-center gap-1 rounded px-1 py-0.5 hover:bg-muted hover:text-foreground">
        {label}
        <Icon className={cn("size-3", !active && "opacity-40")} />
      </button>
    </TableHead>
  );
}

function TriState({ label, value, onChange }: { label: string; value: boolean | undefined; onChange: (next: boolean | undefined) => void }) {
  return (
    <label className="flex items-center gap-2 text-sm">
      <Checkbox checked={value === true} onCheckedChange={(checked) => onChange(checked ? true : undefined)} />
      {label}
    </label>
  );
}

export function PortfolioTable({ savedOnly = false }: { savedOnly?: boolean }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();

  const [filters, setFilters] = useState<PortfolioFilters>(() => ({
    validity: savedOnly ? "all" : "valid",
    countries: params.get("country") ? [params.get("country") as string] : [],
    roles: params.get("role") ? [params.get("role") as string] : [],
    skills: [],
    job_id: params.get("job") ? Number(params.get("job")) : undefined,
  }));
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [sort, setSort] = useState("match_score");
  const [order, setOrder] = useState<"asc" | "desc">("desc");
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [showFilters, setShowFilters] = useState(Boolean(params.get("country") || params.get("role") || params.get("job")));
  const [visible, setVisible] = useState<Set<ColumnKey>>(new Set(COLUMNS.filter((c) => c.defaultVisible).map((c) => c.key)));
  const openId = params.get("id") ? Number(params.get("id")) : null;

  useEffect(() => {
    try {
      const stored = JSON.parse(window.localStorage.getItem(STORAGE_KEY) ?? "null") as ColumnKey[] | null;
      // eslint-disable-next-line react-hooks/set-state-in-effect
      if (Array.isArray(stored)) setVisible(new Set(stored));
    } catch {
      /* ignore malformed preference */
    }
  }, []);

  const q = useDebounced(search.trim());
  const effective: PortfolioFilters = useMemo(
    () => ({ ...filters, q: q || undefined, favorite: savedOnly ? true : filters.favorite }),
    [filters, q, savedOnly],
  );
  const key = `/api/portfolios${toQuery({ ...effective, page, page_size: pageSize, sort, order })}`;
  const { data, error, isLoading, mutate } = useSWR<PortfolioPage>(key, fetcher, { keepPreviousData: true });
  const { data: facets, mutate: mutateFacets } = useSWR<Facets>("/api/portfolios/facets", fetcher, { revalidateOnFocus: false });

  const update = (patch: Partial<PortfolioFilters>) => {
    setFilters((current) => ({ ...current, ...patch }));
    setPage(1);
    setSelected(new Set());
  };
  const onSort = (column: string) => {
    if (sort === column) setOrder((o) => (o === "asc" ? "desc" : "asc"));
    else {
      setSort(column);
      setOrder(column === "match_score" || column === "scraped_at" || column === "years_experience" ? "desc" : "asc");
    }
    setPage(1);
  };
  const toggleColumn = (column: ColumnKey, on: boolean) => {
    setVisible((current) => {
      const next = new Set(current);
      if (on) next.add(column);
      else next.delete(column);
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify([...next]));
      return next;
    });
  };
  const editing = openId !== null && params.get("edit") === "1";
  const openDetail = (id: number | null, edit = false) => {
    const next = new URLSearchParams(params.toString());
    if (id === null) next.delete("id");
    else next.set("id", String(id));
    if (edit && id !== null) next.set("edit", "1");
    else next.delete("edit");
    router.replace(`${pathname}${next.size ? `?${next}` : ""}`, { scroll: false });
  };
  const refresh = () => {
    void mutate();
    void mutateFacets();
  };

  const items = data?.items ?? [];
  const pageIds = items.map((p) => p.id);
  const allOnPage = pageIds.length > 0 && pageIds.every((id) => selected.has(id));
  const someOnPage = pageIds.some((id) => selected.has(id));

  const activeFilterCount =
    (filters.countries?.length ?? 0) +
    (filters.roles?.length ?? 0) +
    (filters.skills?.length ?? 0) +
    [filters.location || undefined, filters.min_score, filters.max_score, filters.job_id, filters.website_status, filters.has_email, filters.has_phone, filters.has_github, filters.has_linkedin, filters.has_resume].filter(
      (v) => v !== undefined,
    ).length +
    (filters.validity !== (savedOnly ? "all" : "valid") ? 1 : 0);

  const clearFilters = () => {
    setFilters({ validity: savedOnly ? "all" : "valid", countries: [], roles: [], skills: [] });
    setSearch("");
    setPage(1);
    setSelected(new Set());
  };

  const toggleFavorite = async (portfolio: Portfolio) => {
    try {
      await api(`/api/portfolios/${portfolio.id}`, { method: "PATCH", json: { favorite: !portfolio.favorite } });
      refresh();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };
  const bulk = async (action: "delete" | "favorite" | "unfavorite") => {
    const ids = [...selected];
    if (action === "delete" && !window.confirm(`Delete ${ids.length} selected portfolio${ids.length === 1 ? "" : "s"}? This cannot be undone.`)) return;
    try {
      const { affected } = await api<{ affected: number }>("/api/portfolios/bulk", { method: "POST", json: { ids, action } });
      toast.success(`${affected} portfolio${affected === 1 ? "" : "s"} ${action === "delete" ? "deleted" : action === "favorite" ? "saved" : "removed from saved"}`);
      setSelected(new Set());
      refresh();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };
  const dedupe = async () => {
    if (!window.confirm("Remove records that share the same GitHub, LinkedIn or email? The best-scoring record of each group is kept.")) return;
    try {
      const { removed } = await api<{ removed: number }>("/api/portfolios/dedupe", { method: "POST" });
      if (removed) toast.success(`Removed ${removed} duplicate record${removed === 1 ? "" : "s"}`);
      else toast.info("No duplicates found");
      refresh();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };
  const runExport = async (format: ExportFormat, scope: "selected" | "filtered") => {
    try {
      const count = await downloadExport({ format, scope, ids: [...selected], filters: effective, sort, order });
      toast.success(`Exported ${count} portfolio${count === 1 ? "" : "s"} as ${format.toUpperCase()}`);
    } catch (err) {
      toast.error(errorMessage(err));
    }
  };

  const jobItems = [{ value: "any", label: "Any job" }, ...(facets?.jobs ?? []).map((j) => ({ value: String(j.value), label: `#${j.value} · ${j.label}` }))];
  const show = (column: ColumnKey) => visible.has(column);
  const filtered = Boolean(q) || activeFilterCount > 0;

  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="relative w-full sm:w-72">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search name, title, skills, phone, URL…"
            aria-label="Search portfolios"
            className="pl-8"
          />
        </div>
        <Button variant={showFilters ? "secondary" : "outline"} onClick={() => setShowFilters((v) => !v)} aria-expanded={showFilters}>
          <ListFilter className="size-3.5" />
          Filters
          {activeFilterCount > 0 && <Badge className="h-4 min-w-4 px-1 text-[10px]">{activeFilterCount}</Badge>}
        </Button>
        {filtered && (
          <Button variant="ghost" onClick={clearFilters}>
            <X className="size-3.5" />
            Clear
          </Button>
        )}

        <div className="ml-auto flex flex-wrap items-center gap-2">
          {selected.size > 0 && (
            <>
              <span className="text-sm text-muted-foreground">{selected.size} selected</span>
              <Button variant="outline" onClick={() => bulk(savedOnly ? "unfavorite" : "favorite")}>
                <Star className="size-3.5" />
                {savedOnly ? "Unsave" : "Save"}
              </Button>
              <Button variant="destructive" onClick={() => bulk("delete")}>
                <Trash2 className="size-3.5" />
                Delete
              </Button>
            </>
          )}
          <DropdownMenu>
            <DropdownMenuTrigger render={<Button variant="outline" />}>
              <Download className="size-3.5" />
              Export
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-56">
              {(["selected", "filtered"] as const).map((scope) => (
                <DropdownMenuGroup key={scope}>
                  <DropdownMenuLabel>
                    {scope === "selected" ? `Selected rows (${selected.size})` : `${filtered ? "Filtered" : "All"} results (${data?.total ?? 0})`}
                  </DropdownMenuLabel>
                  {(["xlsx", "csv", "json", "txt"] as const).map((format) => (
                    <DropdownMenuItem key={format} disabled={scope === "selected" ? selected.size === 0 : !data?.total} onClick={() => runExport(format, scope)}>
                      {format === "xlsx" ? "Excel (.xlsx)" : format.toUpperCase()}
                    </DropdownMenuItem>
                  ))}
                  {scope === "selected" && <DropdownMenuSeparator />}
                </DropdownMenuGroup>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
          {!savedOnly && (
            <Button variant="outline" onClick={dedupe} title="Remove records describing the same person">
              <CopyMinus className="size-3.5" />
              Remove duplicates
            </Button>
          )}
          <DropdownMenu>
            <DropdownMenuTrigger render={<Button variant="outline" size="icon" aria-label="Choose columns" />}>
              <Columns3 className="size-3.5" />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-44">
              <DropdownMenuGroup>
                <DropdownMenuLabel>Columns</DropdownMenuLabel>
                {COLUMNS.map((column) => (
                  <DropdownMenuCheckboxItem key={column.key} checked={visible.has(column.key)} onCheckedChange={(checked) => toggleColumn(column.key, checked)} closeOnClick={false}>
                    {column.label}
                  </DropdownMenuCheckboxItem>
                ))}
              </DropdownMenuGroup>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>

      {showFilters && (
        <Card size="sm" className="mb-3 overflow-visible">
          <div className="grid gap-x-4 gap-y-3 px-3 md:grid-cols-2 xl:grid-cols-4">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="f-countries">Countries</Label>
              <TagInput id="f-countries" value={filters.countries ?? []} onChange={(v) => update({ countries: v })} suggestions={facets?.countries.map((c) => c.value)} allowCustom={false} placeholder="Any country" />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="f-location">City, state or region</Label>
              <Input id="f-location" value={filters.location ?? ""} onChange={(e) => update({ location: e.target.value || undefined })} placeholder="e.g. Austin, Texas, Ontario" />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="f-roles">Roles</Label>
              <TagInput id="f-roles" value={filters.roles ?? []} onChange={(v) => update({ roles: v })} suggestions={facets?.roles.map((r) => r.value)} placeholder="Any role" />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="f-skills">Stack / skills (all must match)</Label>
              <TagInput id="f-skills" value={filters.skills ?? []} onChange={(v) => update({ skills: v })} suggestions={facets?.skills.map((s) => s.value)} placeholder="Any skills" />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="f-min">Score range</Label>
              <div className="flex items-center gap-2">
                <Input id="f-min" type="number" min={0} max={100} placeholder="0" value={filters.min_score ?? ""} onChange={(e) => update({ min_score: e.target.value === "" ? undefined : Math.max(0, Math.min(100, Number(e.target.value))) })} aria-label="Minimum score" />
                <span className="text-muted-foreground">–</span>
                <Input type="number" min={0} max={100} placeholder="100" value={filters.max_score ?? ""} onChange={(e) => update({ max_score: e.target.value === "" ? undefined : Math.max(0, Math.min(100, Number(e.target.value))) })} aria-label="Maximum score" />
              </div>
            </div>
            <div className="flex flex-col gap-1.5">
              <Label>Show</Label>
              <Select items={VALIDITY_ITEMS} value={filters.validity ?? "valid"} onValueChange={(v) => update({ validity: v as PortfolioFilters["validity"] })}>
                <SelectTrigger className="w-full" aria-label="Validity">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {VALIDITY_ITEMS.map((item) => (
                    <SelectItem key={item.value} value={item.value}>
                      {item.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="flex flex-col gap-1.5">
              <Label>From job</Label>
              <Select items={jobItems} value={filters.job_id !== undefined ? String(filters.job_id) : "any"} onValueChange={(v) => update({ job_id: v === "any" ? undefined : Number(v) })}>
                <SelectTrigger className="w-full" aria-label="Job">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {jobItems.map((item) => (
                    <SelectItem key={item.value} value={item.value}>
                      {item.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="flex flex-col gap-1.5 md:col-span-2">
              <Label>Must have</Label>
              <div className="flex min-h-8 flex-wrap items-center gap-x-4 gap-y-2">
                <TriState label="Email" value={filters.has_email} onChange={(v) => update({ has_email: v })} />
                <TriState label="Phone" value={filters.has_phone} onChange={(v) => update({ has_phone: v })} />
                <TriState label="GitHub" value={filters.has_github} onChange={(v) => update({ has_github: v })} />
                <TriState label="LinkedIn" value={filters.has_linkedin} onChange={(v) => update({ has_linkedin: v })} />
                <TriState label="Resume" value={filters.has_resume} onChange={(v) => update({ has_resume: v })} />
                <TriState label="Site unavailable" value={filters.website_status === "unavailable" ? true : undefined} onChange={(v) => update({ website_status: v ? "unavailable" : undefined })} />
              </div>
            </div>
          </div>
        </Card>
      )}

      {error && <ErrorState message={errorMessage(error)} className="mb-3" />}

      <Card className="gap-0 py-0">
        {isLoading && !data ? (
          <TableSkeleton />
        ) : items.length === 0 ? (
          <EmptyState
            icon={savedOnly ? Star : Database}
            title={filtered ? "No portfolios match these filters" : savedOnly ? "No saved portfolios yet" : "The portfolio database is empty"}
            description={
              filtered
                ? "Try removing a filter or broadening the search."
                : savedOnly
                  ? "Use the star on any portfolio to keep it here."
                  : "Run a search or import URLs to fill the database."
            }
          >
            {filtered ? (
              <Button variant="outline" onClick={clearFilters}>Clear filters</Button>
            ) : savedOnly ? (
              <Button nativeButton={false} render={<Link href="/portfolios" />}>Browse portfolios</Button>
            ) : (
              <>
                <Button nativeButton={false} render={<Link href="/search" />}>New search</Button>
                <Button variant="outline" nativeButton={false} render={<Link href="/import" />}>Import files</Button>
              </>
            )}
          </EmptyState>
        ) : (
          <Table className={cn("text-[13px]", isLoading && "opacity-60 transition-opacity")}>
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead className="w-9 pl-3">
                  <Checkbox
                    aria-label="Select all rows on this page"
                    checked={allOnPage}
                    indeterminate={!allOnPage && someOnPage}
                    onCheckedChange={(checked) =>
                      setSelected((current) => {
                        const next = new Set(current);
                        pageIds.forEach((id) => (checked ? next.add(id) : next.delete(id)));
                        return next;
                      })
                    }
                  />
                </TableHead>
                <TableHead className="w-8 px-0" aria-label="Saved" />
                <TableHead className="w-8 px-0" aria-label="Edit" />
                <SortHeader label="Name" column="full_name" sort={sort} order={order} onSort={onSort} />
                {COLUMNS.filter((c) => show(c.key)).map((column) => (
                  <SortHeader key={column.key} label={column.label} column={column.sort} sort={sort} order={order} onSort={onSort} className={column.key === "score" ? "w-16" : undefined} />
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {items.map((p) => (
                <TableRow key={p.id} data-state={selected.has(p.id) ? "selected" : undefined} className="cursor-pointer" onClick={() => openDetail(p.id)}>
                  <TableCell className="pl-3" onClick={(e) => e.stopPropagation()}>
                    <Checkbox
                      aria-label={`Select ${p.full_name ?? p.portfolio_url}`}
                      checked={selected.has(p.id)}
                      onCheckedChange={(checked) =>
                        setSelected((current) => {
                          const next = new Set(current);
                          if (checked) next.add(p.id);
                          else next.delete(p.id);
                          return next;
                        })
                      }
                    />
                  </TableCell>
                  <TableCell className="px-0" onClick={(e) => e.stopPropagation()}>
                    <button type="button" onClick={() => toggleFavorite(p)} aria-label={p.favorite ? "Remove from saved" : "Save portfolio"} aria-pressed={p.favorite} className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground">
                      <Star className={cn("size-3.5", p.favorite && "fill-current text-primary")} />
                    </button>
                  </TableCell>
                  <TableCell className="px-0" onClick={(e) => e.stopPropagation()}>
                    <button type="button" onClick={() => openDetail(p.id, true)} aria-label={`Edit ${p.full_name ?? hostOf(p.portfolio_url)}`} title="Edit this record" className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground">
                      <Pencil className="size-3.5" />
                    </button>
                  </TableCell>
                  <TableCell className="max-w-56">
                    <div className="truncate font-medium">{p.full_name ?? <span className="font-normal text-muted-foreground">Unknown</span>}</div>
                    <a href={p.portfolio_url} target="_blank" rel="noopener noreferrer" onClick={(e) => e.stopPropagation()} className="inline-flex max-w-full items-center gap-1 text-xs text-muted-foreground hover:text-primary">
                      <span className="truncate">{hostOf(p.portfolio_url)}</span>
                      <ExternalLink className="size-3 shrink-0" />
                    </a>
                  </TableCell>
                  {show("title") && <TableCell className="max-w-48 truncate">{p.professional_title ?? <span className="text-muted-foreground">Unknown</span>}</TableCell>}
                  {show("location") && (
                    <TableCell className="max-w-44 truncate">{p.location ?? p.country ?? <span className="text-muted-foreground">Unknown</span>}</TableCell>
                  )}
                  {show("skills") && (
                    <TableCell className="max-w-64">
                      <div className="flex items-center gap-1 overflow-hidden">
                        {p.skills.slice(0, 3).map((skill) => (
                          <Badge key={skill} variant="secondary" className="shrink-0 font-normal">
                            {skill}
                          </Badge>
                        ))}
                        {p.skills.length > 3 && <span className="shrink-0 text-xs text-muted-foreground">+{p.skills.length - 3}</span>}
                        {p.skills.length === 0 && <span className="text-muted-foreground">–</span>}
                      </div>
                    </TableCell>
                  )}
                  {show("score") && (
                    <TableCell>
                      <ScoreBadge score={p.match_score} />
                    </TableCell>
                  )}
                  {show("email") && (
                    <TableCell className="max-w-48 truncate" onClick={(e) => p.business_email && e.stopPropagation()}>
                      {p.business_email ? (
                        <a href={`mailto:${p.business_email}`} className="hover:text-primary hover:underline">
                          {p.business_email}
                        </a>
                      ) : (
                        <span className="text-muted-foreground">–</span>
                      )}
                    </TableCell>
                  )}
                  {show("phone") && (
                    <TableCell className="whitespace-nowrap tabular-nums" onClick={(e) => p.business_phone && e.stopPropagation()}>
                      {p.business_phone ? (
                        <a href={`tel:${p.business_phone.replace(/[^+\d]/g, "")}`} className="hover:text-primary hover:underline">
                          {p.business_phone}
                        </a>
                      ) : (
                        <span className="text-muted-foreground">–</span>
                      )}
                    </TableCell>
                  )}
                  {show("links") && (
                    <TableCell onClick={(e) => e.stopPropagation()}>
                      <div className="flex gap-1">
                        {[
                          { href: p.github, label: "GitHub" },
                          { href: p.linkedin, label: "LinkedIn" },
                          { href: p.resume_url, label: "CV" },
                        ].map((link) =>
                          link.href ? (
                            <a key={link.label} href={link.href} target="_blank" rel="noopener noreferrer" className="rounded border px-1.5 py-px text-[11px] text-muted-foreground hover:border-primary hover:text-primary">
                              {link.label}
                            </a>
                          ) : null,
                        )}
                        {!p.github && !p.linkedin && !p.resume_url && <span className="text-muted-foreground">–</span>}
                      </div>
                    </TableCell>
                  )}
                  {show("years") && <TableCell className="tabular-nums">{p.years_experience !== null ? `${p.years_experience}+ yrs` : <span className="text-muted-foreground">–</span>}</TableCell>}
                  {show("status") && (
                    <TableCell>
                      <span className={cn("inline-flex items-center gap-1.5", p.website_status === "unavailable" && "text-destructive")}>
                        <span className={cn("size-1.5 rounded-full", p.website_status === "active" ? "bg-success" : "bg-destructive")} />
                        {p.website_status === "active" ? "Active" : "Unavailable"}
                      </span>
                    </TableCell>
                  )}
                  {show("url") && <TableCell className="max-w-56 truncate font-mono text-xs">{p.portfolio_url}</TableCell>}
                  {show("scraped") && <TableCell className="whitespace-nowrap text-muted-foreground">{formatDate(p.scraped_at, false)}</TableCell>}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}

        {data && data.total > 0 && (
          <div className="flex flex-wrap items-center gap-3 border-t px-3 py-2 text-sm text-muted-foreground">
            <span className="tabular-nums">
              {(data.page - 1) * data.page_size + 1}–{Math.min(data.page * data.page_size, data.total)} of {data.total.toLocaleString()}
            </span>
            <div className="ml-auto flex items-center gap-2">
              <span className="hidden sm:inline">Rows per page</span>
              <Select
                items={PAGE_SIZES.map((n) => ({ value: String(n), label: String(n) }))}
                value={String(pageSize)}
                onValueChange={(v) => {
                  setPageSize(Number(v));
                  setPage(1);
                }}
              >
                <SelectTrigger size="sm" className="w-18" aria-label="Rows per page">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {PAGE_SIZES.map((n) => (
                    <SelectItem key={n} value={String(n)}>
                      {n}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <span className="tabular-nums">
                Page {data.page} of {data.pages}
              </span>
              <Button variant="outline" size="icon-sm" disabled={data.page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))} aria-label="Previous page">
                <ChevronLeft className="size-3.5" />
              </Button>
              <Button variant="outline" size="icon-sm" disabled={data.page >= data.pages} onClick={() => setPage((p) => p + 1)} aria-label="Next page">
                <ChevronRight className="size-3.5" />
              </Button>
            </div>
          </div>
        )}
      </Card>

      <PortfolioDetailSheet id={openId} editing={editing} onEditingChange={(edit) => openDetail(openId, edit)} onClose={() => openDetail(null)} onChanged={refresh} />
    </>
  );
}
