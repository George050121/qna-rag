import { ExternalLink } from 'lucide-react';
import type { Post, ResourceType } from '../lib/types';

// Historical Q&A citations point at the student app; keep the reader in this
// app's own base path (docs/design-rag.md, A.3).
function citationHref(url: string): string {
  const marker = '/student/questions/';
  const at = url.indexOf(marker);
  if (at === -1) return url;
  return import.meta.env.BASE_URL + 'questions/' + url.slice(at + marker.length);
}

// Shown before each source, so readers can tell a syllabus rule from an old
// thread. Skipped when the label already starts with it ("Syllabus › …").
const SOURCE_KINDS: Record<ResourceType, string> = {
  syllabus: 'Syllabus',
  schedule: 'Schedule',
  repo_markdown: 'Course repo',
  repo_pdf: 'PDF',
  historical_qa: 'Past question',
};

// The note and the sources list under an AI-generated post. Once staff verify
// the post, the header already says so, so the note drops the warning.
export function AiAnswerNotes({ post }: { post: Post }) {
  const citations = post.citations ?? [];
  return (
    <div className="mt-4 border-t border-line-muted pt-3 space-y-2 text-sm">
      {!post.is_accepted && (
        <p className="text-muted">
          Written automatically and not yet checked by staff, so it may be wrong
          {citations.length > 0 ? '; check the sources below' : ''}. Still stuck? Post a follow-up.
        </p>
      )}
      {citations.length > 0 && <SourceList citations={citations} />}
    </div>
  );
}

function SourceList({ citations }: { citations: Post['citations'] }) {
  return (
    <div>
      <p className="text-[11px] font-semibold uppercase tracking-wider text-secondary">Sources</p>
      <ol className="mt-1 list-decimal pl-5 space-y-0.5">
        {citations.map((c, i) => (
          <li key={i} className="text-muted">
            {!c.label.toLowerCase().startsWith(SOURCE_KINDS[c.resource_type].toLowerCase()) && (
              <span className="text-secondary">{SOURCE_KINDS[c.resource_type]}: </span>
            )}
            <a
              href={citationHref(c.url)}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-accent underline underline-offset-2 hover:text-accent-hover"
            >
              {c.label}
              <ExternalLink size={12} aria-hidden />
              <span className="sr-only">(opens in a new tab)</span>
            </a>
          </li>
        ))}
      </ol>
    </div>
  );
}
