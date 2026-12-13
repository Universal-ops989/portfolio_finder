"use client";

import { Eye, KeyRound, Loader2, Play, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import useSWR from "swr";

import { ErrorState, PageHeader } from "@/components/common";
import { TagInput } from "@/components/tag-input";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { api, errorMessage, fetcher, type Criteria, type Job, type Options, type Settings } from "@/lib/api";
import { titleCase } from "@/lib/format";

const EMPTY: Criteria = {
  titles: [],
  keywords: [],
  skills: [],
  countries: [],
  state: null,
  city: null,
  min_years_experience: null,
  portfolio_types: ["personal"],
  website_domain: null,
  max_results: 100,
  auto_continue: false,
  required_fields: [],
  excluded_keywords: [],
  excluded_domains: [],
  min_score: null,
  provider: null,
};

const EXAMPLE: Partial<Criteria> = {
  titles: ["Software Engineer"],
  countries: ["United States"],
  skills: ["React", "Python", "Node.js"],
  portfolio_types: ["personal", "github_pages", "vercel", "netlify"],
  max_results: 100,
};

interface Preview {
  queries: string[];
  provider: string;
  provider_configured: boolean;
  more_variations: number;
  max_api_requests: number;
}

function Field({ label, hint, htmlFor, children }: { label: string; hint?: string; htmlFor?: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={htmlFor}>{label}</Label>
      {children}
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

function CheckList({
  options,
  value,
  onChange,
}: {
  options: { value: string; label: string }[];
  value: string[];
  onChange: (next: string[]) => void;
}) {
  return (
    <div className="grid gap-x-4 gap-y-2 sm:grid-cols-2">
      {options.map((option) => (
        <label key={option.value} className="flex items-center gap-2 text-sm">
          <Checkbox
            checked={value.includes(option.value)}
            onCheckedChange={(checked) =>
              onChange(checked ? [...value, option.value] : value.filter((v) => v !== option.value))
            }
          />
          {option.label}
        </label>
      ))}
    </div>
  );
}

export default function SearchPage() {
  const router = useRouter();
  const { data: options } = useSWR<Options>("/api/meta/options", fetcher, { revalidateOnFocus: false });
  const { data: settings } = useSWR<Settings>("/api/settings", fetcher);
  const [criteria, setCriteria] = useState<Criteria>(EMPTY);
  const [touchedMax, setTouchedMax] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState<"preview" | "start" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const set = <K extends keyof Criteria>(key: K, value: Criteria[K]) => {
    setCriteria((current) => ({ ...current, [key]: value }));
    setPreview(null);
  };
  const maxResults = touchedMax ? criteria.max_results : (settings?.max_results ?? criteria.max_results);
  const payload = { ...criteria, max_results: maxResults };
  const provider = criteria.provider ?? settings?.search_provider ?? "brave";
  const providerInfo = options?.providers.find((p) => p.value === provider);
  const providerItems = (options?.providers ?? []).map((p) => ({ value: p.value, label: p.requires_key ? p.label : `${p.label} (free, no key)` }));
  const isGitHub = provider === "github";
  const hasLocation = criteria.countries.length > 0 || Boolean(criteria.city) || Boolean(criteria.state);
  // Either part is enough: who to look for, or where.
  const canSearch = criteria.titles.length + criteria.keywords.length + criteria.skills.length > 0 || hasLocation;
  const providerKey = `${provider}_api_key` as keyof Settings["secrets"];
  const missingKey = settings && providerInfo?.requires_key !== false ? !settings.secrets[providerKey]?.configured : false;

  const runPreview = async () => {
    setBusy("preview");
    setError(null);
    try {
      setPreview(await api<Preview>("/api/jobs/preview", { method: "POST", json: payload }));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  };

  const start = async () => {
    setBusy("start");
    setError(null);
    try {
      const job = await api<Job>("/api/jobs", { method: "POST", json: { criteria: payload } });
      toast.success("Search started", { description: `${job.queries.length} queries queued.` });
      router.push(`/live?job=${job.id}`);
    } catch (err) {
      setError(errorMessage(err));
      setBusy(null);
    }
  };

  return (
    <>
      <PageHeader title="New Search" description="Describe who you are looking for. Queries are generated and run automatically.">
        <Button
          variant="ghost"
          onClick={() => {
            setCriteria({ ...EMPTY, ...EXAMPLE });
            setTouchedMax(true);
            setPreview(null);
          }}
        >
          Load example
        </Button>
        <Button
          variant="ghost"
          onClick={() => {
            setCriteria(EMPTY);
            setTouchedMax(false);
            setPreview(null);
            setError(null);
          }}
        >
          <RotateCcw className="size-3.5" />
          Reset
        </Button>
      </PageHeader>

      {missingKey && (
        <div className="mb-4 flex flex-wrap items-center gap-2 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-sm">
          <KeyRound className="size-4 shrink-0 text-warning" />
          <span className="flex-1">
            No API key is configured for the selected search provider ({titleCase(provider)}). Add one, or switch the provider to GitHub, which is
            free and needs no key.
          </span>
          <Button size="sm" variant="outline" nativeButton={false} render={<Link href="/settings" />}>
            Open settings
          </Button>
        </div>
      )}

      <form
        className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px]"
        onSubmit={(event) => {
          event.preventDefault();
          if (canSearch && !busy) void start();
        }}
      >
        <div className="flex flex-col gap-4">
          <Card size="sm">
            <CardHeader>
              <CardTitle>Who</CardTitle>
              <CardDescription>Optional. Leave empty to find any portfolio in the location below.</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4 md:grid-cols-2">
              <Field label="Professional titles" htmlFor="titles" hint="Each title is searched separately.">
                <TagInput id="titles" value={criteria.titles} onChange={(v) => set("titles", v)} suggestions={options?.roles} placeholder="Software Engineer, Data Scientist…" />
              </Field>
              <Field label="Technical skills (stack)" htmlFor="skills" hint="Used in queries and for match scoring.">
                <TagInput id="skills" value={criteria.skills} onChange={(v) => set("skills", v)} suggestions={options?.skills} placeholder="React, Python, Node.js…" />
              </Field>
              <Field label="Keywords" htmlFor="keywords" hint="Extra phrases that must appear, e.g. “open source”.">
                <TagInput id="keywords" value={criteria.keywords} onChange={(v) => set("keywords", v)} placeholder="Add keywords" />
              </Field>
              <Field label="Minimum years of experience" htmlFor="years" hint="Applied only where a site states it publicly.">
                <Input
                  id="years"
                  type="number"
                  min={0}
                  max={60}
                  value={criteria.min_years_experience ?? ""}
                  onChange={(e) => set("min_years_experience", e.target.value === "" ? null : Number(e.target.value))}
                  placeholder="Any"
                />
              </Field>
            </CardContent>
          </Card>

          <Card size="sm">
            <CardHeader>
              <CardTitle>Where</CardTitle>
              <CardDescription>
                {isGitHub
                  ? "The most specific place is used: city, then state or province, then countries."
                  : "A location on its own is enough. Leave empty to search worldwide for the people described above."}
              </CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4 md:grid-cols-3">
              <div className="md:col-span-3">
                <Field label="Countries" htmlFor="countries">
                  <TagInput id="countries" value={criteria.countries} onChange={(v) => set("countries", v)} suggestions={options?.countries} placeholder="United States, Canada…" />
                </Field>
              </div>
              <Field label="State or province" htmlFor="state">
                <Input id="state" value={criteria.state ?? ""} onChange={(e) => set("state", e.target.value || null)} placeholder="California" />
              </Field>
              <Field label="City" htmlFor="city">
                <Input id="city" value={criteria.city ?? ""} onChange={(e) => set("city", e.target.value || null)} placeholder="San Francisco" />
              </Field>
              <Field label="Website domain" htmlFor="domain" hint="Restrict to one domain or TLD, e.g. .dev">
                <Input id="domain" value={criteria.website_domain ?? ""} onChange={(e) => set("website_domain", e.target.value || null)} placeholder="Any" />
              </Field>
            </CardContent>
          </Card>

          <Card size="sm">
            <CardHeader>
              <CardTitle>Portfolio type</CardTitle>
              <CardDescription>Where the portfolio is hosted.</CardDescription>
            </CardHeader>
            <CardContent>
              <CheckList options={options?.portfolio_types ?? []} value={criteria.portfolio_types} onChange={(v) => set("portfolio_types", v)} />
            </CardContent>
          </Card>

          <Card size="sm">
            <CardHeader>
              <CardTitle>Requirements and exclusions</CardTitle>
              <CardDescription>Results missing required information are stored but not counted as valid portfolios.</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4 md:grid-cols-2">
              <div className="md:col-span-2">
                <Field label="Required information">
                  <CheckList
                    options={(options?.required_fields ?? []).map((f) => ({ value: f, label: titleCase(f).replace("Url", "URL") }))}
                    value={criteria.required_fields}
                    onChange={(v) => set("required_fields", v)}
                  />
                </Field>
              </div>
              <Field label="Excluded keywords" htmlFor="excluded-keywords">
                <TagInput id="excluded-keywords" value={criteria.excluded_keywords} onChange={(v) => set("excluded_keywords", v)} placeholder="agency, template…" />
              </Field>
              <Field label="Excluded domains" htmlFor="excluded-domains" hint="Job boards and social networks are always excluded.">
                <TagInput id="excluded-domains" value={criteria.excluded_domains} onChange={(v) => set("excluded_domains", v)} placeholder="example.com" />
              </Field>
            </CardContent>
          </Card>
        </div>

        <div className="flex flex-col gap-4 lg:sticky lg:top-0 lg:self-start">
          <Card size="sm">
            <CardHeader>
              <CardTitle>Run</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-4">
              <Field
                label="Search provider"
                hint={
                  isGitHub
                    ? hasLocation
                      ? "Finds developers whose GitHub profile is in this location and who use the selected stack, then scrapes their personal site."
                      : "Finds portfolio repositories on GitHub and scrapes the websites they link to. Add a location to search by where developers are."
                    : "Searches the web with generated queries."
                }
              >
                <Select items={providerItems} value={provider} onValueChange={(v) => set("provider", String(v))}>
                  <SelectTrigger className="w-full" aria-label="Search provider">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {providerItems.map((item) => (
                      <SelectItem key={item.value} value={item.value}>
                        {item.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </Field>
              <Field label="Maximum results" htmlFor="max-results" hint="Stop discovering after this many websites (1–5,000).">
                <Input
                  id="max-results"
                  type="number"
                  min={1}
                  max={5000}
                  value={maxResults}
                  onChange={(e) => {
                    setTouchedMax(true);
                    set("max_results", Math.max(1, Math.min(5000, Number(e.target.value) || 1)));
                  }}
                />
              </Field>
              <label className="flex items-start gap-3">
                <Switch checked={criteria.auto_continue} onCheckedChange={(checked) => set("auto_continue", checked)} className="mt-0.5" />
                <span>
                  <span className="block text-sm font-medium">Auto-continue until the maximum</span>
                  <span className="block text-xs text-muted-foreground">
                    When every query has been read first, keep searching with new variations of the same conditions (cities in the state, more
                    phrasings and hosting sites). Stops at the maximum, when no variations are left, or when two batches in a row find nothing new.
                    Uses more API requests.
                  </span>
                </span>
              </label>
              <Field label="Minimum relevance score" htmlFor="min-score" hint={`Default from settings: ${settings?.min_score ?? 50}`}>
                <Input
                  id="min-score"
                  type="number"
                  min={0}
                  max={100}
                  value={criteria.min_score ?? ""}
                  onChange={(e) => set("min_score", e.target.value === "" ? null : Math.max(0, Math.min(100, Number(e.target.value))))}
                  placeholder={String(settings?.min_score ?? 50)}
                />
              </Field>
              {error && <ErrorState message={error} />}
              <div className="flex gap-2">
                <Button type="button" variant="outline" className="flex-1" disabled={!canSearch || busy !== null} onClick={runPreview}>
                  {busy === "preview" ? <Loader2 className="size-3.5 animate-spin" /> : <Eye className="size-3.5" />}
                  Preview queries
                </Button>
                <Button type="submit" className="flex-1" disabled={!canSearch || busy !== null || missingKey}>
                  {busy === "start" ? <Loader2 className="size-3.5 animate-spin" /> : <Play className="size-3.5" />}
                  Start search
                </Button>
              </div>
              {!canSearch && (
                <p className="text-xs text-muted-foreground">
                  Fill in “Who” or “Where” to enable the search.
                </p>
              )}
            </CardContent>
          </Card>

          {preview && (
            <Card size="sm">
              <CardHeader>
                <CardTitle>{preview.queries.length} generated queries</CardTitle>
                <CardDescription>
                  Via {titleCase(preview.provider)}
                  {preview.more_variations > 0 && <> · then up to {preview.more_variations.toLocaleString()} more variations (auto-continue)</>} · up to{" "}
                  {preview.max_api_requests.toLocaleString()} API requests
                </CardDescription>
              </CardHeader>
              <CardContent>
                <ol className="flex max-h-80 flex-col gap-1 overflow-auto font-mono text-xs">
                  {preview.queries.map((query, index) => (
                    <li key={query} className="flex gap-2 rounded bg-muted/60 px-2 py-1">
                      <span className="w-5 shrink-0 text-right text-muted-foreground">{index + 1}</span>
                      <span className="break-all">{query}</span>
                    </li>
                  ))}
                </ol>
              </CardContent>
            </Card>
          )}
        </div>
      </form>
    </>
  );
}
