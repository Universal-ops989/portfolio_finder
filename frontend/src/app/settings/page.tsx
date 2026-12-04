"use client";

import { Check, Loader2, PlugZap, Save, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import useSWR from "swr";

import { ErrorState, PageHeader } from "@/components/common";
import { TagInput } from "@/components/tag-input";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { api, errorMessage, fetcher, type SecretState, type Settings } from "@/lib/api";

type SecretKey = keyof Settings["secrets"];
type Editable = Omit<Settings, "secrets" | "database">;

const PROVIDERS = [
  { value: "brave", label: "Brave Search API" },
  { value: "serper", label: "Serper (Google results)" },
  { value: "github", label: "GitHub (free, no key needed)" },
];

const NO_SECRETS: Record<SecretKey, string> = { brave_api_key: "", serper_api_key: "", github_api_key: "", anthropic_api_key: "" };

function NumberField({
  id,
  label,
  hint,
  value,
  onChange,
  min,
  max,
  step = 1,
  suffix,
}: {
  id: string;
  label: string;
  hint?: string;
  value: number;
  onChange: (value: number) => void;
  min: number;
  max: number;
  step?: number;
  suffix?: string;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      <div className="flex items-center gap-2">
        <Input id={id} type="number" min={min} max={max} step={step} value={Number.isNaN(value) ? "" : value} onChange={(e) => onChange(e.target.valueAsNumber)} />
        {suffix && <span className="shrink-0 text-sm text-muted-foreground">{suffix}</span>}
      </div>
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

function SecretField({
  id,
  label,
  state,
  value,
  onChange,
  onClear,
  help,
}: {
  id: string;
  label: string;
  state: SecretState;
  value: string;
  onChange: (value: string) => void;
  onClear: () => void;
  help: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-center justify-between gap-2">
        <Label htmlFor={id}>{label}</Label>
        {state.configured ? (
          <span className="flex items-center gap-1 text-xs text-success">
            <Check className="size-3" />
            Configured ({state.hint}
            {state.source === "environment" ? ", from environment" : ""})
          </span>
        ) : (
          <span className="text-xs text-muted-foreground">Not configured</span>
        )}
      </div>
      <div className="flex gap-2">
        <Input
          id={id}
          type="password"
          autoComplete="off"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={state.configured ? "Enter a new key to replace the stored one" : "Paste API key"}
        />
        {state.source === "database" && (
          <Button type="button" variant="outline" size="icon" onClick={onClear} aria-label={`Remove stored ${label}`} title="Remove stored key">
            <Trash2 className="size-3.5" />
          </Button>
        )}
      </div>
      <p className="text-xs text-muted-foreground">{help}</p>
    </div>
  );
}

export default function SettingsPage() {
  const { data, error, mutate } = useSWR<Settings>("/api/settings", fetcher, { revalidateOnFocus: false });
  const [form, setForm] = useState<Editable | null>(null);
  const [secrets, setSecrets] = useState<Record<SecretKey, string>>(NO_SECRETS);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);

  useEffect(() => {
    if (data && !form) {
      const { secrets: _secrets, database: _database, ...editable } = data;
      void _secrets;
      void _database;
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setForm(editable);
    }
  }, [data, form]);

  const set = <K extends keyof Editable>(key: K, value: Editable[K]) => setForm((current) => (current ? { ...current, [key]: value } : current));

  const save = async (extra: Record<string, unknown> = {}) => {
    if (!form) return;
    setSaving(true);
    try {
      const typed = Object.fromEntries(Object.entries(secrets).filter(([, value]) => value.trim() !== ""));
      const next = await api<Settings>("/api/settings", { method: "PUT", json: { ...form, ...typed, ...extra } });
      await mutate(next, { revalidate: false });
      setSecrets(NO_SECRETS);
      toast.success("Settings saved");
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const testSearch = async () => {
    if (!form) return;
    setTesting(true);
    try {
      const result = await api<{ ok: boolean; message: string }>("/api/settings/test-search", { method: "POST", json: { provider: form.search_provider } });
      if (result.ok) toast.success(result.message);
      else toast.error(result.message);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setTesting(false);
    }
  };

  if (error) return <ErrorState message={errorMessage(error)} />;
  if (!data || !form) {
    return (
      <>
        <PageHeader title="Settings" />
        <Skeleton className="h-96 w-full" />
      </>
    );
  }
  const unsavedSecret = Object.values(secrets).some((value) => value.trim() !== "");

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <PageHeader title="Settings" description="API keys are stored encrypted on the backend and are never sent back to the browser.">
        <Button type="submit" disabled={saving}>
          {saving ? <Loader2 className="size-3.5 animate-spin" /> : <Save className="size-3.5" />}
          Save changes
        </Button>
      </PageHeader>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card size="sm">
          <CardHeader>
            <CardTitle>Search provider</CardTitle>
            <CardDescription>Official APIs used to discover portfolio websites. GitHub is free and needs no key.</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <div className="flex flex-col gap-1.5">
              <Label>Provider</Label>
              <div className="flex gap-2">
                <Select items={PROVIDERS} value={form.search_provider} onValueChange={(v) => set("search_provider", String(v))}>
                  <SelectTrigger className="w-full" aria-label="Search provider">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {PROVIDERS.map((item) => (
                      <SelectItem key={item.value} value={item.value}>
                        {item.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <Button type="button" variant="outline" onClick={testSearch} disabled={testing || unsavedSecret} title={unsavedSecret ? "Save the new key first" : "Run one test query"}>
                  {testing ? <Loader2 className="size-3.5 animate-spin" /> : <PlugZap className="size-3.5" />}
                  Test
                </Button>
              </div>
            </div>
            <SecretField
              id="brave-key"
              label="Brave Search API key"
              state={data.secrets.brave_api_key}
              value={secrets.brave_api_key}
              onChange={(v) => setSecrets((s) => ({ ...s, brave_api_key: v }))}
              onClear={() => save({ brave_api_key: "" })}
              help={<>Create a key at api-dashboard.search.brave.com.</>}
            />
            <SecretField
              id="serper-key"
              label="Serper API key"
              state={data.secrets.serper_api_key}
              value={secrets.serper_api_key}
              onChange={(v) => setSecrets((s) => ({ ...s, serper_api_key: v }))}
              onClear={() => save({ serper_api_key: "" })}
              help={<>Create a key at serper.dev. New accounts include free searches.</>}
            />
            <SecretField
              id="github-key"
              label="GitHub token (optional)"
              state={data.secrets.github_api_key}
              value={secrets.github_api_key}
              onChange={(v) => setSecrets((s) => ({ ...s, github_api_key: v }))}
              onClear={() => save({ github_api_key: "" })}
              help={
                <>
                  Not required. A free personal access token with no scopes (github.com → Settings → Developer settings) triples the search speed and also
                  finds the website listed on each profile.
                </>
              }
            />
            <NumberField id="max-results" label="Default maximum results" value={form.max_results} onChange={(v) => set("max_results", v)} min={1} max={5000} hint="Pre-filled on the New Search form." />
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader>
            <CardTitle>Scraping</CardTitle>
            <CardDescription>robots.txt is always respected; logins, CAPTCHAs and bot protection are never bypassed.</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-4 sm:grid-cols-2">
            <NumberField id="concurrency" label="Maximum concurrent requests" value={form.max_concurrency} onChange={(v) => set("max_concurrency", v)} min={1} max={32} />
            <NumberField id="delay" label="Request delay" value={form.request_delay} onChange={(v) => set("request_delay", v)} min={0} max={60} step={0.1} suffix="s" hint="Between requests to the same site." />
            <NumberField id="timeout" label="Request timeout" value={form.request_timeout} onChange={(v) => set("request_timeout", v)} min={2} max={120} suffix="s" />
            <NumberField id="retries" label="Retry limit" value={form.retry_limit} onChange={(v) => set("retry_limit", v)} min={0} max={6} />
            <NumberField id="pages" label="Pages per website" value={form.max_pages_per_site} onChange={(v) => set("max_pages_per_site", v)} min={1} max={20} hint="Home plus about, projects, contact…" />
            <NumberField id="min-score" label="Minimum relevance score" value={form.min_score} onChange={(v) => set("min_score", v)} min={0} max={100} hint="Sites scoring lower are not counted as portfolios." />
            <label className="flex items-start gap-3 sm:col-span-2">
              <Switch checked={form.use_browser} onCheckedChange={(checked) => set("use_browser", checked)} className="mt-0.5" />
              <span>
                <span className="block text-sm font-medium">Render JavaScript websites with Playwright</span>
                <span className="block text-xs text-muted-foreground">Used only when a site returns an empty page without JavaScript. Requires `playwright install chromium`.</span>
              </span>
            </label>
            <label className="flex items-start gap-3 sm:col-span-2">
              <Switch checked={form.collect_phone} onCheckedChange={(checked) => set("collect_phone", checked)} className="mt-0.5" />
              <span>
                <span className="block text-sm font-medium">Collect published phone numbers</span>
                <span className="block text-xs text-muted-foreground">
                  Stores a number only when the site owner published it for contact (a call link or a labelled number). Check the privacy rules that apply to you
                  before using phone numbers for outreach.
                </span>
              </span>
            </label>
            <div className="flex flex-col gap-1.5 sm:col-span-2">
              <Label htmlFor="excluded">Excluded domains</Label>
              <TagInput id="excluded" value={form.excluded_domains} onChange={(v) => set("excluded_domains", v)} placeholder="example.com" />
              <p className="text-xs text-muted-foreground">Never scraped, in searches and imports alike.</p>
            </div>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader>
            <CardTitle>AI-assisted extraction (optional)</CardTitle>
            <CardDescription>Uses Claude to fill gaps in extracted data and double-check classification. Everything works without it.</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <label className="flex items-start gap-3">
              <Switch checked={form.ai_enabled} onCheckedChange={(checked) => set("ai_enabled", checked)} className="mt-0.5" />
              <span>
                <span className="block text-sm font-medium">Enable AI extraction</span>
                <span className="block text-xs text-muted-foreground">Sends the scraped page text of each site to the Anthropic API. Usage is billed to your key.</span>
              </span>
            </label>
            <SecretField
              id="anthropic-key"
              label="Anthropic API key"
              state={data.secrets.anthropic_api_key}
              value={secrets.anthropic_api_key}
              onChange={(v) => setSecrets((s) => ({ ...s, anthropic_api_key: v }))}
              onClear={() => save({ anthropic_api_key: "" })}
              help={<>Create a key in the Claude Console.</>}
            />
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="ai-model">Model</Label>
              <Input id="ai-model" value={form.ai_model} onChange={(e) => set("ai_model", e.target.value)} className="font-mono text-xs" />
            </div>
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader>
            <CardTitle>Database</CardTitle>
            <CardDescription>Configured on the backend with the DATABASE_URL environment variable.</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-3 text-sm">
            <div className="grid grid-cols-[90px_minmax(0,1fr)] gap-2">
              <span className="text-muted-foreground">Engine</span>
              <span className="font-medium">{data.database.dialect === "sqlite" ? "SQLite" : data.database.dialect === "postgresql" ? "PostgreSQL" : data.database.dialect}</span>
              <span className="text-muted-foreground">Connection</span>
              <span className="break-all font-mono text-xs">{data.database.url}</span>
            </div>
            <p className="text-xs text-muted-foreground">
              SQLite is the default for local use. For PostgreSQL set DATABASE_URL (see .env.example) and restart the backend; the schema is migrated automatically.
            </p>
          </CardContent>
        </Card>
      </div>
    </form>
  );
}
