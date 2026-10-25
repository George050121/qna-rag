import { useEffect, useRef, useState } from 'react';
import { ChevronDown, ChevronRight, RefreshCw, ExternalLink, Eye, Link2, Plus, Upload } from 'lucide-react';
import { api } from '../lib/api';
import { useCourse } from '../lib/CourseContext';
import type {
  CourseResource,
  Fallback,
  IngestionProfile,
  ResourceChunk,
  CourseResourceType,
  SyncStatus,
  UploadPreview,
} from '../lib/types';
import { Badge } from '../components/ui/badge';
import { Button } from '../components/ui/button';
import { Card, CardContent, CardHeader } from '../components/ui/card';
import { Input } from '../components/ui/input';
import { Textarea } from '../components/ui/textarea';

// Course resources and ingestion profiles (docs/design-rag.md, C.4 and D.5).
// T6: the sample data is ingested "through your own staff UI", by upload.

const TYPE_LABEL: Record<CourseResourceType, string> = {
  SYLLABUS: 'Syllabus',
  SCHEDULE: 'Schedule',
  REPOSITORY: 'Repository',
};

const selectClass =
  'w-full rounded-md border border-line bg-surface px-3 py-2 text-primary ' +
  'focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/30';

function errorText(err: unknown, fallback: string) {
  return err instanceof Error ? err.message : fallback;
}

const CHUNK_TYPES = ['syllabus', 'schedule', 'repo_markdown', 'repo_pdf'] as const;

function describe(f: Fallback | undefined) {
  if (!f) return '?';
  if (f.kind === 'sliding_window') return `window ${f.size}/${f.overlap}`;
  return `semantic ≥${f.similarity_threshold}, max ${f.max_size}`;
}

function chunkingSummary(chunking: Record<string, Fallback>) {
  const parts = CHUNK_TYPES.map((t) => describe(chunking[t]));
  if (parts.every((p) => p === parts[0])) return `all types: ${parts[0]} tokens`;
  return CHUNK_TYPES.map((t, i) => `${t}: ${parts[i]}`).join(' · ');
}

function StatusBadge({ status }: { status: SyncStatus }) {
  const variant = status === 'DONE' ? 'success' : status === 'FAILED' ? 'warning' : 'outline';
  const label = { QUEUED: 'Queued', RUNNING: 'Ingesting…', DONE: 'Ingested', FAILED: 'Failed' }[status];
  return <Badge variant={variant}>{label}</Badge>;
}

// ---------------------------------------------------------------------------
// Profiles
// ---------------------------------------------------------------------------

function ProfilesCard({
  courseId,
  profiles,
  onChange,
}: {
  courseId: number;
  profiles: IngestionProfile[];
  onChange: () => Promise<void>;
}) {
  const [models, setModels] = useState<string[]>([]);
  const [open, setOpen] = useState(false);
  const [name, setName] = useState('sliding-window');
  const [model, setModel] = useState('');
  const [maxTokens, setMaxTokens] = useState(256);
  const [size, setSize] = useState(200);
  const [overlap, setOverlap] = useState(40);
  const [docPrefix, setDocPrefix] = useState('');
  const [queryPrefix, setQueryPrefix] = useState('');
  const [perType, setPerType] = useState(false);
  const [chunkingJson, setChunkingJson] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [queued, setQueued] = useState<number | null>(null);
  const [freezing, setFreezing] = useState<number | null>(null);
  const [unfreezeId, setUnfreezeId] = useState<number | null>(null);

  async function setFrozen(profileId: number, frozen: boolean) {
    setError('');
    setFreezing(profileId);
    try {
      await api.patch(`/courses/${courseId}/rag/profiles/${profileId}/freeze`, { frozen });
      setUnfreezeId(null);
      await onChange();
    } catch (err) {
      setError(errorText(err, 'Could not update the profile freeze state'));
    } finally {
      setFreezing(null);
    }
  }

  async function backfill(profileId: number) {
    setError('');
    try {
      await api.post(`/courses/${courseId}/rag/profiles/${profileId}/backfill`);
      setQueued(profileId);
      setTimeout(() => void onChange(), 1500);
    } catch (err) {
      setError(errorText(err, 'Failed to queue the re-ingest'));
    }
  }

  useEffect(() => {
    api
      .get<string[]>(`/courses/${courseId}/rag/embedding-models`)
      .then((m) => {
        setModels(m);
        setModel((current) => current || m[0] || '');
      })
      .catch(() => setModels([]));
  }, [courseId]);

  function uniform(): Record<string, Fallback> {
    const fallback: Fallback = { kind: 'sliding_window', size, overlap };
    return Object.fromEntries(CHUNK_TYPES.map((t) => [t, fallback]));
  }

  async function create(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError('');
    try {
      let chunking: Record<string, Fallback>;
      try {
        chunking = perType ? JSON.parse(chunkingJson) : uniform();
      } catch {
        throw new Error('The per-type chunking settings are not valid JSON');
      }
      await api.post(`/courses/${courseId}/rag/profiles`, {
        name,
        embedding_model: model,
        max_embed_tokens: maxTokens,
        document_prefix: docPrefix,
        query_prefix: queryPrefix,
        chunking,
      });
      setOpen(false);
      await onChange();
    } catch (err) {
      setError(errorText(err, 'Failed to create the profile'));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card className="mb-6">
      <CardHeader className="flex items-center justify-between">
        <h3 className="text-lg font-semibold text-primary">Ingestion profiles</h3>
        <Button variant="outline" size="sm" onClick={() => setOpen((o) => !o)}>
          <span className="flex items-center gap-1.5">
            <Plus size={14} /> New profile
          </span>
        </Button>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="text-sm text-muted">
          Each profile keeps its own copy of every resource. A profile's settings can't be changed
          once it's created; make a new one instead.
        </p>
        {profiles.length === 0 && (
          <p className="text-sm text-warning">
            No profile yet. Create one before adding resources.
          </p>
        )}
        <ul className="divide-y divide-line-muted">
          {profiles.map((p) => (
            <li key={p.id} className="py-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
              <span className="font-semibold text-primary">{p.name}</span>
              <span className="text-secondary">{p.embedding_model}</span>
              <span className="text-muted">{chunkingSummary(p.chunking)}</span>
              {p.frozen ? (
                <Badge variant="outline">Frozen</Badge>
              ) : (
                <Button
                  variant="ghost"
                  size="sm"
                  className="ml-auto"
                  title="Ingest every resource and the course's resolved Q&A threads into this profile again"
                  onClick={() => void backfill(p.id)}
                >
                  {queued === p.id ? 'Queued' : 'Re-ingest'}
                </Button>
              )}
              <Button variant="outline" size="sm" disabled={freezing !== null}
                aria-label={`${p.frozen ? 'Unfreeze' : 'Freeze'} ${p.name}`}
                onClick={() => p.frozen ? setUnfreezeId(p.id) : void setFrozen(p.id, true)}>
                {freezing === p.id ? 'Waiting for ingestion…' : p.frozen ? 'Unfreeze' : 'Freeze'}
              </Button>
              {unfreezeId === p.id && (
                <div className="w-full rounded-lg border border-line p-3 space-y-2" role="group" aria-label="Confirm unfreeze">
                  <p className="text-warning">Unfreezing lets ingestion change this profile. Re-run the harness and commit a new report before relying on evaluation results.</p>
                  <Button size="sm" disabled={freezing !== null} onClick={() => void setFrozen(p.id, false)}>Confirm unfreeze</Button>
                  <Button size="sm" variant="ghost" disabled={freezing !== null} onClick={() => setUnfreezeId(null)}>Cancel</Button>
                </div>
              )}
            </li>
          ))}
        </ul>

        {error && !open && <p className="text-danger text-sm">{error}</p>}
        {open && (
          <form onSubmit={create} className="grid grid-cols-2 gap-3 pt-2 border-t border-line-muted">
            <label className="col-span-2 text-sm text-secondary">
              Name
              <Input value={name} onChange={(e) => setName(e.target.value)} required />
            </label>
            <label className="col-span-2 text-sm text-secondary">
              Embedding model
              <select className={selectClass} value={model} onChange={(e) => setModel(e.target.value)}>
                {models.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </label>
            <label className="text-sm text-secondary">
              Model's input limit (tokens)
              <Input type="number" min={1} value={maxTokens} onChange={(e) => setMaxTokens(Number(e.target.value))} />
            </label>
            <span />
            <label className="col-span-2 flex items-center gap-2 text-sm text-secondary">
              <input
                type="checkbox"
                checked={perType}
                onChange={(e) => {
                  setPerType(e.target.checked);
                  if (e.target.checked && !chunkingJson) setChunkingJson(JSON.stringify(uniform(), null, 2));
                }}
              />
              Different fallback chunker per resource type (sliding window or semantic)
            </label>
            {perType ? (
              <label className="col-span-2 text-sm text-secondary">
                Chunking per type (JSON). Semantic:{' '}
                <code className="text-xs">
                  {'{"kind": "semantic", "similarity_threshold": 0.25, "max_size": 200, "overflow": {"size": 200, "overlap": 40}}'}
                </code>
                <Textarea
                  className="font-mono text-xs"
                  rows={14}
                  value={chunkingJson}
                  onChange={(e) => setChunkingJson(e.target.value)}
                />
              </label>
            ) : (
              <>
                <label className="text-sm text-secondary">
                  Chunk size (tokens)
                  <Input type="number" min={1} value={size} onChange={(e) => setSize(Number(e.target.value))} />
                </label>
                <label className="text-sm text-secondary">
                  Overlap (tokens)
                  <Input type="number" min={0} value={overlap} onChange={(e) => setOverlap(Number(e.target.value))} />
                </label>
              </>
            )}
            <label className="col-span-2 text-sm text-secondary">
              Document prefix (optional)
              <Input value={docPrefix} onChange={(e) => setDocPrefix(e.target.value)} />
            </label>
            <label className="col-span-2 text-sm text-secondary">
              Query prefix (optional; can span lines, e.g. gte-Qwen2's instruction)
              <Textarea rows={2} className="font-mono text-xs" value={queryPrefix} onChange={(e) => setQueryPrefix(e.target.value)} />
            </label>
            {error && <p className="col-span-2 text-danger text-sm">{error}</p>}
            <div className="col-span-2">
              <Button type="submit" disabled={saving || !model}>
                {saving ? 'Creating…' : 'Create profile'}
              </Button>
            </div>
          </form>
        )}
      </CardContent>
    </Card>
  );
}

// ---------------------------------------------------------------------------
// Adding a resource: by URL, or by upload with a preview of every link path
// ---------------------------------------------------------------------------

function defaultSourceBase(file: File) {
  return file.name.toLowerCase().endsWith('.zip') ? file.name.slice(0, -4) : file.name;
}

function AddResourceCard({ courseId, onAdded }: { courseId: number; onAdded: () => Promise<void> }) {
  const [mode, setMode] = useState<'upload' | 'url'>('upload');
  const [type, setType] = useState<CourseResourceType>('SYLLABUS');
  const [title, setTitle] = useState('');
  const [url, setUrl] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [sourceBase, setSourceBase] = useState('');
  const [keepTop, setKeepTop] = useState(false);
  const [preview, setPreview] = useState<UploadPreview | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  function reset() {
    setTitle('');
    setUrl('');
    setFile(null);
    setSourceBase('');
    setKeepTop(false);
    setPreview(null);
    if (fileInput.current) fileInput.current.value = '';
  }

  function form(withTitle: boolean) {
    const data = new FormData();
    data.append('file', file as File);
    data.append('resource_type', type);
    data.append('source_base', sourceBase);
    data.append('keep_top_folder', String(keepTop));
    if (withTitle) data.append('title', title || (file as File).name);
    return data;
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError('');
    try {
      await action();
    } catch (err) {
      setError(errorText(err, 'Request failed'));
    } finally {
      setBusy(false);
    }
  }

  const previewUpload = () =>
    run(async () => {
      setPreview(await api.upload<UploadPreview>(`/courses/${courseId}/rag/resources/upload/preview`, form(false)));
    });

  const submitUpload = () =>
    run(async () => {
      await api.upload(`/courses/${courseId}/rag/resources/upload`, form(true));
      reset();
      await onAdded();
    });

  const submitUrl = (e: React.FormEvent) => {
    e.preventDefault();
    void run(async () => {
      await api.post(`/courses/${courseId}/rag/resources`, { resource_type: type, title, url });
      reset();
      await onAdded();
    });
  };

  const tab = (value: 'upload' | 'url', label: string, Icon: typeof Upload) => (
    <button
      type="button"
      onClick={() => {
        setMode(value);
        setError('');
      }}
      className={`flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-md ${
        mode === value ? 'bg-accent/15 text-accent' : 'text-secondary hover:text-primary'
      }`}
    >
      <Icon size={14} /> {label}
    </button>
  );

  const accept = type === 'REPOSITORY' ? '.zip,.md,.pdf' : '.html,.htm';

  return (
    <Card className="mb-6">
      <CardHeader className="flex items-center justify-between">
        <h3 className="text-lg font-semibold text-primary">Add a resource</h3>
        <div className="flex gap-1">
          {tab('upload', 'Upload', Upload)}
          {tab('url', 'By URL', Link2)}
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        <label className="block text-sm text-secondary">
          Type
          <select
            className={selectClass}
            value={type}
            onChange={(e) => {
              setType(e.target.value as CourseResourceType);
              setPreview(null);
            }}
          >
            <option value="SYLLABUS">Syllabus page</option>
            <option value="SCHEDULE">Schedule page</option>
            <option value="REPOSITORY">
              {mode === 'upload' ? 'Repository (.zip, .md or .pdf)' : 'Repository (GitLab URL, cloned with GITLAB_TOKEN)'}
            </option>
          </select>
        </label>
        <label className="block text-sm text-secondary">
          Title
          <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Syllabus" />
        </label>

        {mode === 'url' ? (
          <form onSubmit={submitUrl} className="space-y-3">
            <label className="block text-sm text-secondary">
              {type === 'REPOSITORY' ? 'Repository URL' : 'Page URL'}
              <Input
                type="url"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                required
                placeholder={type === 'REPOSITORY' ? 'https://git.doit.wisc.edu/group/project' : 'https://…'}
              />
            </label>
            {error && <p className="text-danger text-sm">{error}</p>}
            <Button type="submit" disabled={busy || !title}>
              {busy ? 'Registering…' : 'Register and ingest'}
            </Button>
          </form>
        ) : (
          <div className="space-y-3">
            <label className="block text-sm text-secondary">
              File
              <input
                ref={fileInput}
                type="file"
                accept={accept}
                onChange={(e) => {
                  const f = e.target.files?.[0] ?? null;
                  setFile(f);
                  setPreview(null);
                  if (f) setSourceBase(defaultSourceBase(f));
                }}
                className="block w-full text-sm text-secondary file:mr-3 file:rounded-md file:border file:border-line file:bg-surface-muted file:px-3 file:py-1.5 file:text-primary"
              />
            </label>
            <label className="block text-sm text-secondary">
              Path this upload stands for (<code>source_base</code>)
              <Input
                value={sourceBase}
                onChange={(e) => {
                  setSourceBase(e.target.value);
                  setPreview(null);
                }}
                placeholder="e.g. eval/sample_data/repo"
              />
              <span className="text-xs text-muted">
                Citation links contain this path. For the T6 sample data, use the repository path, such as{' '}
                <code>eval/sample_data/web/syllabus.html</code> or <code>eval/sample_data/repo</code>.
              </span>
            </label>
            {type === 'REPOSITORY' && file?.name.toLowerCase().endsWith('.zip') && (
              <label className="flex items-center gap-2 text-sm text-secondary">
                <input
                  type="checkbox"
                  checked={keepTop}
                  onChange={(e) => {
                    setKeepTop(e.target.checked);
                    setPreview(null);
                  }}
                />
                Keep the zip's top folder in the paths
              </label>
            )}

            {preview && (
              <div className="rounded-md border border-line-muted bg-surface-muted p-3 text-sm">
                <p className="font-semibold text-primary mb-1">
                  {preview.files.length} file{preview.files.length === 1 ? '' : 's'} will be linked as:
                </p>
                <ul className="font-mono text-xs text-secondary space-y-0.5 break-all">
                  {preview.files.map((f) => (
                    <li key={f.link_path}>{f.link_path}</li>
                  ))}
                </ul>
                {preview.skipped.length > 0 && (
                  <>
                    <p className="font-semibold text-primary mt-2 mb-1">Skipped</p>
                    <ul className="text-xs text-muted space-y-0.5">
                      {preview.skipped.map((s) => (
                        <li key={s.name}>
                          <span className="font-mono">{s.name}</span>: {s.reason}
                        </li>
                      ))}
                    </ul>
                  </>
                )}
              </div>
            )}

            {error && <p className="text-danger text-sm">{error}</p>}
            <div className="flex gap-2">
              <Button variant="outline" disabled={busy || !file || !sourceBase} onClick={previewUpload}>
                <span className="flex items-center gap-1.5">
                  <Eye size={16} /> Preview paths
                </span>
              </Button>
              <Button disabled={busy || !preview} onClick={submitUpload}>
                <span className="flex items-center gap-1.5">
                  <Upload size={16} /> {busy ? 'Working…' : 'Upload and ingest'}
                </span>
              </Button>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

// ---------------------------------------------------------------------------
// Resource list, with each resource's chunks and their citation links
// ---------------------------------------------------------------------------

function ChunkList({ courseId, resourceId, profiles }: { courseId: number; resourceId: number; profiles: IngestionProfile[] }) {
  const [profileId, setProfileId] = useState(profiles[0]?.id);
  const [chunks, setChunks] = useState<ResourceChunk[] | null>(null);

  useEffect(() => {
    if (!profileId) return;
    setChunks(null);
    api
      .get<ResourceChunk[]>(`/courses/${courseId}/rag/profiles/${profileId}/resources/${resourceId}/chunks`)
      .then(setChunks)
      .catch(() => setChunks([]));
  }, [courseId, resourceId, profileId]);

  return (
    <div className="mt-3 space-y-2">
      {profiles.length > 1 && (
        <select className={`${selectClass} max-w-xs text-sm`} value={profileId} onChange={(e) => setProfileId(Number(e.target.value))}>
          {profiles.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      )}
      {chunks === null ? (
        <p className="text-sm text-muted">Loading chunks…</p>
      ) : chunks.length === 0 ? (
        <p className="text-sm text-muted">No chunks in this profile.</p>
      ) : (
        <ol className="space-y-1 text-sm">
          {chunks.map((c) => (
            <li key={c.id} className="flex items-start gap-2">
              <span className="text-muted w-6 text-right shrink-0">{c.chunk_index + 1}</span>
              <a
                href={c.citation_url}
                target="_blank"
                rel="noreferrer"
                className="text-accent hover:underline inline-flex items-start gap-1"
                title={c.text.slice(0, 300)}
              >
                {c.rel_path && <span className="font-mono text-xs text-muted mr-1 whitespace-nowrap">{c.rel_path}</span>}
                {c.section_path || '(untitled)'} <ExternalLink size={12} className="mt-1 shrink-0" />
              </a>
              {c.frag_status && c.frag_status !== 'exact' && (
                <Badge variant="warning" title={c.frag_note}>
                  {c.frag_status === 'none' ? 'no highlight' : 'trimmed'}
                </Badge>
              )}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

export default function ResourcesPage() {
  const { courseId } = useCourse();
  const [profiles, setProfiles] = useState<IngestionProfile[]>([]);
  const [resources, setResources] = useState<CourseResource[]>([]);
  const [expanded, setExpanded] = useState<number | null>(null);
  const [loadError, setLoadError] = useState('');

  async function load() {
    if (!courseId) return;
    try {
      const [p, r] = await Promise.all([
        api.get<IngestionProfile[]>(`/courses/${courseId}/rag/profiles`),
        api.get<CourseResource[]>(`/courses/${courseId}/rag/resources`),
      ]);
      setProfiles(p);
      setResources(r);
      setLoadError('');
    } catch (err) {
      setLoadError(errorText(err, 'Failed to load resources'));
    }
  }

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [courseId]);

  // Re-sync (docs/design-rag.md, C.6): fetch or clone again, replace the chunks
  // in every unfrozen profile. The confirmation is C.6's wording.
  async function resync(r: CourseResource) {
    if (!courseId) return;
    const what = r.resource_type === 'REPOSITORY' ? 'cloned again' : 'fetched again';
    const ok = window.confirm(
      `Re-sync "${r.title}"?\n\n` +
        `The source is ${what}. When that finishes, new questions are answered from the updated content; until then they use the current version.\n\n` +
        'Frozen profiles are skipped. Existing AI answers don\'t change: links in older answers open the updated version, and their highlights may be off.',
    );
    if (!ok) return;
    try {
      await api.post(`/courses/${courseId}/rag/resources/${r.id}/resync`);
      await load();
    } catch (err) {
      setLoadError(errorText(err, 'Failed to start the re-sync'));
    }
  }

  // Ingestion runs in the background; poll while anything is still going.
  const pending = resources.some((r) => r.sync_status === 'QUEUED' || r.sync_status === 'RUNNING');
  useEffect(() => {
    if (!pending) return;
    const timer = setInterval(() => void load(), 3000);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pending, courseId]);

  if (!courseId) return null;

  return (
    <div className="p-8 max-w-3xl mx-auto">
      <h2 className="text-2xl font-bold text-primary mb-6">Course resources</h2>
      {loadError && <p className="text-danger text-sm mb-4">{loadError}</p>}

      <ProfilesCard courseId={courseId} profiles={profiles} onChange={load} />
      {profiles.length > 0 && <AddResourceCard courseId={courseId} onAdded={load} />}

      <div className="space-y-3">
        {resources.map((r) => (
          <Card key={r.id} className="px-6 py-4">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="font-semibold text-primary flex items-center gap-2">
                  {r.title} <StatusBadge status={r.sync_status} />
                </p>
                <p className="text-sm text-secondary">
                  {TYPE_LABEL[r.resource_type]} · {r.provided_via === 'URL' ? 'by URL' : 'uploaded'}
                </p>
                <p className="text-xs text-muted font-mono break-all">{r.source_base}</p>
                {r.sync_error && <p className="text-danger text-sm mt-1">{r.sync_error}</p>}
              </div>
              <div className="flex shrink-0 gap-1">
                {r.provided_via === 'URL' && (r.sync_status === 'DONE' || r.sync_status === 'FAILED') && (
                  <Button variant="ghost" size="sm" onClick={() => void resync(r)}>
                    <span className="flex items-center gap-1">
                      <RefreshCw size={14} /> Re-sync
                    </span>
                  </Button>
                )}
                {r.sync_status === 'DONE' && (
                  <Button variant="ghost" size="sm" onClick={() => setExpanded(expanded === r.id ? null : r.id)}>
                    <span className="flex items-center gap-1">
                      {expanded === r.id ? <ChevronDown size={14} /> : <ChevronRight size={14} />} Chunks
                    </span>
                  </Button>
                )}
              </div>
            </div>
            {expanded === r.id && <ChunkList courseId={courseId} resourceId={r.id} profiles={profiles} />}
          </Card>
        ))}
      </div>
    </div>
  );
}
