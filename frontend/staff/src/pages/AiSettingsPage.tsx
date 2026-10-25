import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Sparkles } from 'lucide-react';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Textarea } from '../components/ui/textarea';
import { api } from '../lib/api';
import { useCourse } from '../lib/CourseContext';
import type { IngestionProfile, RagSettings } from '../lib/types';

export default function AiSettingsPage() {
  const { courseId, courses, loading } = useCourse();
  if (loading) return <p className="p-8 text-muted" role="status">Loading course…</p>;
  if (!courseId) return <p className="p-8 text-muted">No course is available.</p>;
  const name = courses.find((course) => course.id === courseId)?.name ?? 'this course';
  // Remount on a course change so late requests and unsaved values cannot
  // cross course boundaries.
  return <SettingsForm key={courseId} courseId={courseId} courseName={name} />;
}

function SettingsForm({ courseId, courseName }: { courseId: number; courseName: string }) {
  const [saved, setSaved] = useState<RagSettings | null>(null);
  const [draft, setDraft] = useState<RagSettings | null>(null);
  const [profiles, setProfiles] = useState<IngestionProfile[]>([]);
  const [models, setModels] = useState<string[]>([]);
  const [modelError, setModelError] = useState('');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [saving, setSaving] = useState(false);
  const [reload, setReload] = useState(0);
  const base = `/courses/${courseId}/rag`;

  useEffect(() => {
    let active = true;
    setError('');
    setModelError('');
    void Promise.all([
      api.get<RagSettings>(`${base}/settings`),
      api.get<IngestionProfile[]>(`${base}/profiles`),
    ]).then(([settings, available]) => {
      if (!active) return;
      setSaved(settings);
      setDraft(settings);
      setProfiles(available);
    }).catch((err: unknown) => {
      if (active) setError(err instanceof Error ? err.message : 'Could not load AI settings');
    });
    // Model availability must not block turning off automatic answers.
    void api.get<string[]>(`${base}/generation-models`).then((available) => {
      if (active) setModels(available);
    }).catch((err: unknown) => {
      if (active) setModelError(err instanceof Error ? err.message : 'Could not load models');
    });
    return () => { active = false; };
  }, [base, reload]);

  function change<K extends keyof RagSettings>(key: K, value: RagSettings[K]) {
    setDraft((current) => current ? { ...current, [key]: value } : current);
    setMessage('');
  }

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!draft) return;
    setSaving(true);
    setError('');
    setMessage('');
    try {
      const updated = await api.put<RagSettings>(`${base}/settings`, {
        enabled: draft.enabled,
        live_profile_id: draft.live_profile_id,
        similarity_threshold: draft.similarity_threshold,
        generation_model: draft.generation_model,
        system_prompt: draft.system_prompt,
      });
      setSaved(updated);
      setDraft(updated);
      setMessage('Settings saved. They apply to new questions.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save AI settings');
    } finally {
      setSaving(false);
    }
  }

  const dirty = JSON.stringify(draft) !== JSON.stringify(saved);
  const selectClass = 'w-full rounded-lg border border-line bg-surface px-3 py-2 text-sm text-primary focus:outline-none focus:ring-2 focus:ring-accent';

  return (
    <main className="max-w-3xl mx-auto p-6 sm:p-8">
      <div className="flex items-center gap-2 mb-2">
        <Sparkles className="text-ai" size={24} aria-hidden="true" />
        <h1 className="text-2xl font-bold text-primary">AI answer settings</h1>
      </div>
      <p className="text-secondary mb-6">Manage automatic answers for {courseName}.</p>
      {error && <p role="alert" className="mb-4 text-sm text-danger">{error}</p>}
      {!draft ? (
        error ? <Button variant="outline" onClick={() => setReload((value) => value + 1)}>Retry</Button>
          : <p role="status" className="text-muted">Loading AI settings…</p>
      ) : (
        <form onSubmit={save} className="space-y-6">
          <fieldset disabled={saving} className="space-y-6 disabled:opacity-70">
            <section className="rounded-xl border border-line bg-surface p-5">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <h2 className="font-semibold text-primary">Automatic answers</h2>
                  <p className="text-sm text-secondary mt-1">Answer new questions using this course’s materials.</p>
                </div>
                <label className="flex items-center gap-2 text-sm font-medium text-primary whitespace-nowrap">
                  <input type="checkbox" className="h-4 w-4 accent-[rgb(var(--ai))]"
                    checked={draft.enabled} disabled={profiles.length === 0 && !draft.enabled}
                    onChange={(event) => change('enabled', event.target.checked)} />
                  {draft.enabled ? 'On' : 'Off'}
                  <span className="sr-only"> — automatic answers</span>
                </label>
              </div>
              <p className="text-sm text-muted mt-4">AI answers are labeled and include sources. Staff review and accept them in the question thread.</p>
              {profiles.length === 0 && (
                <p className="text-sm text-secondary mt-4">Start by <Link to="/resources" className="text-accent underline">creating a profile and adding course materials</Link>. Then select the profile below.</p>
              )}
              {dirty && <p className="text-sm text-ai mt-4">Unsaved changes — the current settings remain active until you save.</p>}
            </section>
            <section className="space-y-5">
              <div>
                <label htmlFor="live-profile" className="block text-sm font-medium text-primary mb-1.5">Live profile</label>
                <select id="live-profile" className={selectClass} value={draft.live_profile_id ?? ''}
                  required={draft.enabled} onChange={(event) => change('live_profile_id', event.target.value ? Number(event.target.value) : null)}>
                  <option value="">Select a profile</option>
                  {profiles.map((profile) => <option key={profile.id} value={profile.id}>{profile.name}{profile.frozen ? ' (frozen)' : ''}</option>)}
                </select>
                <p className="text-xs text-muted mt-1.5">The profile holds the chunks and embedding model used for retrieval.</p>
              </div>
              <div className="grid sm:grid-cols-2 gap-5">
                <div>
                  <label htmlFor="generation-model" className="block text-sm font-medium text-primary mb-1.5">Generation model</label>
                  <select id="generation-model" className={selectClass} value={draft.generation_model}
                    onChange={(event) => change('generation_model', event.target.value)}>
                    {!models.includes(draft.generation_model) && <option value={draft.generation_model}>{draft.generation_model} (availability unconfirmed)</option>}
                    {models.map((model) => <option key={model}>{model}</option>)}
                  </select>
                  <p className="text-xs text-muted mt-1.5">Only models already downloaded to the server can be enabled.</p>
                </div>
                <div>
                  <label htmlFor="threshold" className="block text-sm font-medium text-primary mb-1.5">Similarity threshold</label>
                  <Input id="threshold" type="number" min={0} max={1} step="any" required
                    value={Number.isNaN(draft.similarity_threshold) ? '' : draft.similarity_threshold}
                    onChange={(event) => change('similarity_threshold', event.target.valueAsNumber)} />
                  <p className="text-xs text-muted mt-1.5">0–1. Higher values require a closer match and answer fewer questions.</p>
                </div>
              </div>
              {modelError && <p role="status" className="text-sm text-secondary">Model availability could not be checked. You can still turn off automatic answers without changing the model.</p>}
              <details className="rounded-xl border border-line p-4">
                <summary className="cursor-pointer text-sm font-medium text-primary">System prompt</summary>
                <label htmlFor="system-prompt" className="block text-xs text-muted mt-3 mb-2">Instructions sent to the model with every question. Keep the rule to answer only from course materials.</label>
                <Textarea id="system-prompt" rows={6} required maxLength={8000} value={draft.system_prompt}
                  onChange={(event) => change('system_prompt', event.target.value)} />
              </details>
            </section>
          </fieldset>
          <div className="flex flex-wrap items-center gap-3 border-t border-line-muted pt-5">
            <Button type="submit" disabled={saving || !dirty}>{saving ? 'Saving…' : 'Save settings'}</Button>
            {dirty && <Button type="button" variant="ghost" disabled={saving} onClick={() => { setDraft(saved); setError(''); setMessage(''); }}>Discard changes</Button>}
            {saved?.updated_at && <p className="text-xs text-muted">Last saved {new Date(saved.updated_at.endsWith('Z') ? saved.updated_at : `${saved.updated_at}Z`).toLocaleString()}</p>}
          </div>
          {message && <p role="status" className="text-sm text-success">{message}</p>}
        </form>
      )}
    </main>
  );
}
