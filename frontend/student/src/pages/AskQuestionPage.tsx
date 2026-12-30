import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../lib/api';
import { useCourse } from '../lib/CourseContext';
import type { Category, QuestionDetail, SimilarQuestion } from '../lib/types';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { Textarea } from '../components/ui/textarea';
import { Card, CardContent, CardHeader } from '../components/ui/card';

export default function AskQuestionPage() {
  const { courseId } = useCourse();
  const navigate = useNavigate();
  const [categories, setCategories] = useState<Category[]>([]);
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [similar, setSimilar] = useState<SimilarQuestion[]>([]);

  useEffect(() => {
    if (!courseId) return;
    api.get<Category[]>(`/courses/${courseId}/categories`).then(setCategories);
  }, [courseId]);

  // Look for resolved threads once the student pauses. Purely a hint: if it
  // fails, asking still works, so errors are not shown.
  useEffect(() => {
    const text = `${title}\n${body}`.trim().slice(0, 2000);
    if (!courseId || title.trim().length < 10) {
      setSimilar([]);
      return;
    }
    let current = true;
    const timer = setTimeout(() => {
      api
        .get<SimilarQuestion[]>(
          `/courses/${courseId}/questions/similar?q=${encodeURIComponent(text)}`,
        )
        .then((found) => current && setSimilar(found))
        .catch(() => current && setSimilar([]));
    }, 400);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [courseId, title, body]);

  function toggleCategory(id: number) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!courseId) return;
    if (selected.size === 0) {
      setError('Select at least one category.');
      return;
    }
    setSaving(true);
    setError('');
    try {
      const question = await api.post<QuestionDetail>(`/courses/${courseId}/questions`, {
        title,
        body,
        category_ids: Array.from(selected),
      });
      navigate(`/questions/${question.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to post question');
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="p-8 max-w-2xl mx-auto">
      <Card>
        <CardHeader>
          <h2 className="text-xl font-bold text-primary">Ask a Question</h2>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-4">
            <Input
              placeholder="Question title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              required
            />
            {similar.length > 0 && (
              <div className="rounded-lg border border-line bg-surface-muted p-3" aria-live="polite">
                <p className="text-sm text-muted mb-1">These answered questions may help:</p>
                <ul className="space-y-1">
                  {similar.map((s) => (
                    <li key={s.id}>
                      <a
                        href={`${import.meta.env.BASE_URL}questions/${s.id}`}
                        target="_blank"
                        rel="noreferrer"
                        className="text-sm text-primary underline"
                      >
                        {s.title}
                      </a>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <Textarea
              placeholder="Describe your question in detail…"
              value={body}
              onChange={(e) => setBody(e.target.value)}
              rows={6}
              required
            />
            {categories.length > 0 ? (
              <div>
                <p className="text-sm text-muted mb-2">Categories (select at least one)</p>
                <div className="flex flex-wrap gap-2">
                  {categories.map((c) => (
                    <button
                      type="button"
                      key={c.id}
                      onClick={() => toggleCategory(c.id)}
                      className={`rounded-full px-3 py-1 text-sm border transition-colors ${
                        selected.has(c.id)
                          ? 'bg-accent border-accent text-accent-fg'
                          : 'border-line text-secondary hover:bg-surface-muted'
                      }`}
                    >
                      {c.name}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <p className="text-warning text-sm">
                This course has no categories yet — ask course staff to add one before you can
                post a question.
              </p>
            )}
            {error && <p className="text-danger text-sm">{error}</p>}
            <div className="flex gap-3">
              <Button type="submit" disabled={saving || categories.length === 0}>
                {saving ? 'Posting…' : 'Post Question'}
              </Button>
              <Button type="button" variant="ghost" onClick={() => navigate('/questions')}>
                Cancel
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
