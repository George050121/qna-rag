import type { Post } from '../lib/types';

// Historical Q&A citations point at the student app; keep staff in the staff
// app (docs/design-rag.md, A.3).
function citationHref(url: string): string {
  const marker = '/student/questions/';
  const at = url.indexOf(marker);
  if (at === -1) return url;
  return import.meta.env.BASE_URL + 'questions/' + url.slice(at + marker.length);
}

// The disclaimer and the sources list under an AI-generated post. Staff also
// see each source's similarity, to judge how relevant it was.
export function AiAnswerNotes({ post }: { post: Post }) {
  const citations = post.citations ?? [];
  return (
    <div className="mt-4 border-t border-line-muted pt-3 space-y-2 text-sm">
      <p className="text-muted">
        {post.is_accepted
          ? 'Checked by course staff.'
          : 'Generated automatically from course materials. It may be wrong; check the sources.'}
      </p>
      {citations.length > 0 && (
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-secondary">
            Sources
          </p>
          <ol className="mt-1 list-decimal pl-5 space-y-0.5">
            {citations.map((c, i) => (
              <li key={i} className="text-muted">
                <a
                  href={citationHref(c.url)}
                  target="_blank"
                  rel="noreferrer"
                  className="text-accent underline underline-offset-2 hover:text-accent-hover"
                >
                  {c.label}
                </a>
                <span className="ml-2 tabular-nums" title="Cosine similarity to the question">
                  {c.similarity.toFixed(2)}
                </span>
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
}
